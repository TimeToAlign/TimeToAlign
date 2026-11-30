"""VerovioLoader on MEI fixtures and specimens (validation logic: README.md)."""

from __future__ import annotations

import csv
import importlib
import logging
import sys
import xml.etree.ElementTree as ET
from collections import Counter
from fractions import Fraction
from pathlib import Path

import pyarrow as pa
import pytest

from .conftest import FLOW_CONTROL_DIR, PARANGONAR_DIR, SCORE_DIR, VIENNA_DIR

verovio = pytest.importorskip("verovio")

from tests.helpers import steps  # noqa: E402
from tests.loader.minting import minted  # noqa: E402
from timetoalign.core import IrregularMeasure, MeasureConstituent  # noqa: E402
from timetoalign.core.events import Note, ScoreNote  # noqa: E402
from timetoalign.core.time import struct_to_rational  # noqa: E402
from timetoalign.loader._xml import XML_ID  # noqa: E402
from timetoalign.loader.score import Music21Loader, VerovioLoader  # noqa: E402
from timetoalign.maps import FloatingMeasureMap, MeasureNumberMap  # noqa: E402
from timetoalign.timelines import (  # noqa: E402
    ContinuousLogicalTimeline,
    ContinuousPhysicalTimeline,
    MeasureMap,
    Timeline,
)
from timetoalign.timelines.flow import measure_ranges  # noqa: E402
from timetoalign.timelines.flow.engine import play  # noqa: E402
from timetoalign.timelines.flowcontrol import FlowControlRegistry  # noqa: E402

PINNED_VERSION = "6.4.1"
on_pinned_version = pytest.mark.skipif(
    verovio.toolkit().getVersion().split("-")[0] != PINNED_VERSION,
    reason=f"golden value established with Verovio {PINNED_VERSION}",
)

_MEI_NS = "{http://www.music-encoding.org/ns/mei}"
_STEP_SEMITONES = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}

_HEAD = """<?xml version="1.0" encoding="UTF-8"?>
<mei xmlns="http://www.music-encoding.org/ns/mei" meiversion="5.1">
<meiHead><fileDesc><titleStmt><title>Fixture</title></titleStmt><pubStmt/></fileDesc>
</meiHead><music><body>"""
_TAIL = "</body></music></mei>"


def _score(meter: str, measures: str, staves: int = 1, mdiv: str = "mdiv1") -> str:
    """Wrap measures in one movement with one or two staves."""
    count, unit = meter.split("/")
    staff_defs = "".join(
        f'<staffDef xml:id="sdef{n}" n="{n}" lines="5" clef.shape="{shape}" '
        f'clef.line="{line}"/>'
        for n, shape, line in ((1, "G", 2), (2, "F", 4))[:staves]
    )
    return (
        f'<mdiv xml:id="{mdiv}"><score><scoreDef xml:id="sd_{mdiv}" '
        f'meter.count="{count}" meter.unit="{unit}"><staffGrp xml:id="sg_{mdiv}">'
        f'{staff_defs}</staffGrp></scoreDef><section xml:id="s_{mdiv}">{measures}'
        "</section></score></mdiv>"
    )


def _bar(xml_id: str, n: int, pname: str, attrs: str = "", extra: str = "") -> str:
    """One 2/4 measure holding one half note ``{xml_id}n``."""
    return (
        f'<measure xml:id="{xml_id}" n="{n}" {attrs}><staff xml:id="{xml_id}s" n="1">'
        f'<layer xml:id="{xml_id}l" n="1"><note xml:id="{xml_id}n" pname="{pname}" '
        f'oct="4" dur="2"/></layer></staff>{extra}</measure>'
    )


BASIC = (
    _HEAD
    + _score(
        "9/8",
        """
<measure xml:id="m1" n="1">
  <staff xml:id="m1s1" n="1"><layer xml:id="m1s1l1" n="1">
    <rest xml:id="r1" dur="8"/>
    <chord xml:id="c1" dur="4" staff="2">
      <note xml:id="c1a" pname="c" oct="4"/>
      <note xml:id="c1b" pname="a" oct="3"><accid xml:id="c1bacc" accid.ges="f"/></note>
    </chord>
    <tuplet xml:id="tu1" num="2" numbase="3">
      <note xml:id="d1" pname="e" oct="5" dur="8"/>
      <note xml:id="d2" pname="f" oct="5" dur="8"/>
    </tuplet>
    <note xml:id="t1" pname="g" oct="4" dur="4" dots="1"/>
  </layer></staff>
  <staff xml:id="m1s2" n="2"><layer xml:id="m1s2l1" n="1">
    <note xml:id="b1" pname="c" oct="3" dur="2" dots="1"/>
    <note xml:id="b2" pname="g" oct="2" dur="4" dots="1"/>
  </layer></staff>
  <tempo xml:id="tempo1" staff="1" tstamp="1">Andante très expressif</tempo>
  <tie xml:id="tie1" startid="#t1" endid="#t2"/>
</measure>
<measure xml:id="m2" n="2">
  <staff xml:id="m2s1" n="1"><layer xml:id="m2s1l1" n="1">
    <note xml:id="t2" pname="g" oct="4" dur="4" dots="1"/>
    <note xml:id="t3" pname="a" oct="4" dur="2" dots="1"/>
  </layer></staff>
  <staff xml:id="m2s2" n="2"><layer xml:id="m2s2l1" n="1">
    <rest xml:id="r2" dur="4" dots="1"/>
    <note pname="f" oct="3" dur="2" dots="1" accid="s"/>
  </layer></staff>
  <tie xml:id="tie2" startid="#t3" endid="#outside"/>
</measure>""",
        staves=2,
    )
    + _TAIL
)

GRACE = (
    _HEAD
    + _score(
        "4/4",
        """
<measure xml:id="m1" n="1"><staff xml:id="m1s1" n="1"><layer xml:id="m1s1l1" n="1">
  <note xml:id="a1" pname="c" oct="4" dur="4"/>
  <graceGrp xml:id="gg1" grace="unacc"><note xml:id="g1" pname="e" oct="4" dur="8"/></graceGrp>
  <note xml:id="p1" pname="d" oct="4" dur="4"/>
  <graceGrp xml:id="gg2" grace="acc"><note xml:id="g2" pname="g" oct="4" dur="8"/></graceGrp>
  <note xml:id="p2" pname="f" oct="4" dur="2"/>
</layer></staff></measure>
<measure xml:id="m2" n="2"><staff xml:id="m2s1" n="1"><layer xml:id="m2s1l1" n="1">
  <graceGrp xml:id="gg3" grace="unacc"><note xml:id="g3" pname="b" oct="4" dur="16"/></graceGrp>
  <note xml:id="p3" pname="c" oct="5" dur="2"/>
  <chord xml:id="ch1" dur="2">
    <note xml:id="ch1a" pname="e" oct="4"/>
    <note xml:id="ch1b" pname="g" oct="4"/>
    <note xml:id="ch1c" pname="c" oct="5"/>
  </chord>
</layer></staff><arpeg xml:id="arp1" plist="#ch1a #ch1b #ch1c"/></measure>""",
    )
    + _TAIL
)

_TEMPO_BEAT_2 = '<tempo xml:id="tp1" staff="1" tstamp="2">Allegro</tempo>'
REPEAT = (
    _HEAD
    + _score(
        "2/4",
        _bar("m1", 1, "c", 'left="rptstart"', _TEMPO_BEAT_2)
        + _bar("m2", 2, "d", 'right="rptend"')
        + _bar("m3", 3, "e", 'right="end"'),
    )
    + _TAIL
)

REPEAT_ENDINGS = (
    _HEAD
    + _score(
        "2/4",
        _bar("m1", 1, "c", 'left="rptstart"')
        + _bar("m2", 2, "d", 'right="rptend"')
        + _bar("m3", 3, "e", 'left="rptstart"')
        + '<ending xml:id="e1" n="1">'
        + _bar("m4", 4, "f", 'right="rptend"')
        + '</ending><ending xml:id="e2" n="2">'
        + _bar("m5", 5, "g", 'right="end"')
        + "</ending>",
    )
    + _TAIL
)

TWO_MOVEMENTS = _HEAD + """
<mdiv xml:id="mov1" n="1" label="I"><score>
  <scoreDef xml:id="sd1" meter.count="2" meter.unit="4"><staffGrp xml:id="sg1">
    <staffDef xml:id="sdef1" n="1" lines="5" clef.shape="G" clef.line="2"/>
  </staffGrp></scoreDef>
  <section xml:id="s1">
    <measure xml:id="m1" n="1"><staff xml:id="m1s" n="1"><layer xml:id="m1l" n="1">
      <note xml:id="n1" pname="c" oct="4" dur="4"/><note xml:id="n2" pname="d" oct="4" dur="4"/>
    </layer></staff></measure>
    <measure xml:id="m2" n="2"><staff xml:id="m2s" n="1"><layer xml:id="m2l" n="1">
      <note xml:id="n3" pname="e" oct="4" dur="2"/>
    </layer></staff></measure>
  </section></score></mdiv>
<mdiv xml:id="mov2" n="2" label="II"><score>
  <scoreDef xml:id="sd2" meter.count="3" meter.unit="4"><staffGrp xml:id="sg2">
    <staffDef xml:id="sdef2" n="1" lines="5" clef.shape="G" clef.line="2"/>
  </staffGrp></scoreDef>
  <section xml:id="s2">
    <measure xml:id="m3" n="1"><staff xml:id="m3s" n="1"><layer xml:id="m3l" n="1">
      <note xml:id="n4" pname="f" oct="4" dur="2" dots="1"/>
    </layer></staff>
    <tempo xml:id="t2" staff="1" tstamp="1" midi.bpm="60">Adagio</tempo></measure>
  </section></score></mdiv>""" + _TAIL

FAST = (
    _HEAD
    + _score(
        "2/4",
        """
<measure xml:id="m1" n="1"><staff xml:id="m1s" n="1"><layer xml:id="m1l" n="1">
  <note xml:id="f1" pname="c" oct="4" dur="256"/>
  <note xml:id="f2" pname="d" oct="4" dur="256"/>
  <note xml:id="f3" pname="e" oct="4" dur="256"/>
  <rest xml:id="rf" dur="4"/>
  <rest xml:id="rg" dur="8"/>
  <rest xml:id="rh" dur="16"/>
  <rest xml:id="ri" dur="32"/>
  <rest xml:id="rj" dur="64"/>
  <rest xml:id="rk" dur="256"/>
</layer></staff>
<tempo xml:id="tp" staff="1" tstamp="1" midi.bpm="2000">Presto</tempo></measure>""",
    )
    + _TAIL
)

STARTID = (
    _HEAD
    + _score(
        "2/4",
        """
<measure xml:id="m1" n="1"><staff xml:id="m1s" n="1"><layer xml:id="m1l" n="1">
  <note xml:id="a1" pname="c" oct="4" dur="4"/>
  <chord xml:id="ch1" dur="4">
    <note xml:id="ch1a" pname="e" oct="4"/><note xml:id="ch1b" pname="g" oct="4"/>
  </chord>
</layer></staff>
<tempo xml:id="tc" staff="1" startid="#ch1">Allegro</tempo></measure>
<measure xml:id="m2" n="2"><staff xml:id="m2s" n="1"><layer xml:id="m2l" n="1">
  <tuplet xml:id="tu" num="3" numbase="2">
    <note xml:id="u1" pname="c" oct="5" dur="8"/>
    <note xml:id="u2" pname="d" oct="5" dur="8"/>
    <note xml:id="u3" pname="e" oct="5" dur="8"/>
  </tuplet>
  <note xml:id="a2" pname="f" oct="4" dur="4"/>
</layer></staff>
<tempo xml:id="tn" staff="1" startid="#u2">Meno mosso</tempo></measure>""",
    )
    + _TAIL
)


_SPACE_CONTENT = (
    '<staff xml:id="{m}s1" n="1"><layer xml:id="{m}l1" n="1">{one}</layer></staff>'
    '<staff xml:id="{m}s2" n="2"><layer xml:id="{m}l2" n="1">{two}</layer></staff>'
)
_SPACE_FIRST_BAR = (
    '<note xml:id="x1" pname="c" oct="5" dur="4"/><note xml:id="x2" pname="d" oct="5" dur="2"/>',
    '<note xml:id="y1" pname="c" oct="3" dur="2" dots="1"/>',
)
_SPACE_SECOND_BAR = (
    '<note xml:id="z1" pname="e" oct="5" dur="2" dots="1"/>',
    '<note xml:id="w1" pname="g" oct="2" dur="2"/><note xml:id="w2" pname="a" oct="2" dur="4"/>',
)


def _spaced(at: int, space: str = '<mSpace xml:id="sp{n}"/>') -> str:
    """Three 3/4 measures on two staves, measure *at* holding only *space*."""
    bars = iter((_SPACE_FIRST_BAR, _SPACE_SECOND_BAR))
    measures = []
    for n in (1, 2, 3):
        one, two = (
            (space.format(n=f"{n}a"), space.format(n=f"{n}b"))
            if n == at
            else next(bars)
        )
        content = _SPACE_CONTENT.format(m=f"m{n}", one=one, two=two)
        measures.append(f'<measure xml:id="m{n}" n="{n}">{content}</measure>')
    return _HEAD + _score("3/4", "".join(measures), staves=2) + _TAIL


def _space_bar(xml_id: str, n: int, attrs: str = "", extra: str = "") -> str:
    """One measure holding only ``<mSpace xml:id="{xml_id}sp">``."""
    return (
        f'<measure xml:id="{xml_id}" n="{n}" {attrs}><staff xml:id="{xml_id}s" n="1">'
        f'<layer xml:id="{xml_id}l" n="1"><mSpace xml:id="{xml_id}sp"/></layer></staff>'
        f"{extra}</measure>"
    )


def _tempo(xml_id: str, bpm: int) -> str:
    """A tempo indication at the start of its measure."""
    return (
        f'<tempo xml:id="{xml_id}" staff="1" tstamp="1" midi.bpm="{bpm}">{bpm}</tempo>'
    )


SPACE_REPEAT = (
    _HEAD
    + _score(
        "2/4",
        _bar("m1", 1, "c", 'left="rptstart"')
        + _space_bar("m2", 2, 'right="rptend"')
        + _bar("m3", 3, "e", 'right="end"'),
    )
    + _TAIL
)
SPACE_TEMPO = (
    _HEAD
    + _score(
        "2/4",
        _bar("m1", 1, "c", extra=_tempo("t1", 60))
        + _space_bar("m2", 2)
        + _bar("m3", 3, "e", extra=_tempo("t3", 120)),
    )
    + _TAIL
)
SPACE_TEMPO_INSIDE = (
    _HEAD
    + _score(
        "2/4",
        _bar("m1", 1, "c", extra=_tempo("t1", 60))
        + _space_bar("m2", 2, extra=_tempo("t2", 30))
        + _bar("m3", 3, "e", extra=_tempo("t3", 120)),
    )
    + _TAIL
)
SPACE_FIRST_TEMPO = (
    _HEAD
    + _score(
        "2/4", _space_bar("m1", 1) + _bar("m2", 2, "c", extra=_tempo("t2", 120))
    ).replace('meter.unit="4"', 'meter.unit="4" midi.bpm="60"')
    + _TAIL
)


def _leaf(xml_id: str, bars: str, label: str | None = None) -> str:
    """One 2/4 ``<mdiv>`` holding *bars*, every id unique to it, named by *label*."""
    name = f' label="{label}"' if label is not None else ""
    return (
        f'<mdiv xml:id="{xml_id}"{name}><score><scoreDef xml:id="sd_{xml_id}" '
        f'meter.count="2" meter.unit="4"><staffGrp xml:id="sg_{xml_id}"><staffDef '
        f'xml:id="sdef_{xml_id}" n="1" lines="5" clef.shape="G" clef.line="2"/>'
        f'</staffGrp></scoreDef><section xml:id="s_{xml_id}">{bars}</section>'
        "</score></mdiv>"
    )


def _div(xml_id: str, *parts: str, label: str | None = None) -> str:
    """One ``<mdiv>`` holding the ``<mdiv>``s *parts*, named by *label*."""
    name = f' label="{label}"' if label is not None else ""
    return f'<mdiv xml:id="{xml_id}"{name}>{"".join(parts)}</mdiv>'


NAMED = _HEAD + _leaf("solo", _bar("m1", 1, "c") + _bar("m2", 2, "d"), "Rondo") + _TAIL
SIBLINGS = (
    _HEAD
    + _leaf("first", _bar("m1", 1, "c") + _bar("m2", 2, "d"), "I")
    + _leaf("second", _bar("m3", 3, "e"))
    + _TAIL
)
NESTED = (
    _HEAD
    + _div(
        "work",
        _div(
            "set",
            _div(
                "group",
                _leaf("v1", _bar("m1", 1, "c") + _bar("m2", 2, "d"), "Var. 1"),
                _leaf("v2", _bar("m3", 3, "e")),
            ),
            label="Variationen",
        ),
        _leaf("coda", _bar("m4", 4, "f")),
    )
    + _TAIL
)

DUPLICATE_DYNAM = REPEAT.replace(
    _TEMPO_BEAT_2,
    '<dynam xml:id="dd" staff="1" tstamp="1">p</dynam>'
    '<dynam xml:id="dd" staff="1" tstamp="2">f</dynam>' + _TEMPO_BEAT_2,
)
DUPLICATE_NOTE = REPEAT.replace('<note xml:id="m2n"', '<note xml:id="m1n"')


def _unnumbered_bar(xml_id: str, pname: str, dur: int) -> str:
    """One 2/4 measure without ``@n``, holding one note ``{xml_id}n``."""
    return (
        f'<measure xml:id="{xml_id}"><staff xml:id="{xml_id}s" n="1"><layer '
        f'xml:id="{xml_id}l" n="1"><note xml:id="{xml_id}n" pname="{pname}" oct="4" '
        f'dur="{dur}"/></layer></staff></measure>'
    )


def _half_bar(xml_id: str, n: int, *notes: tuple[str, str, int]) -> str:
    """One 2/4 measure holding the notes ``(xml_id, pname, dur)`` in octave 4."""
    held = "".join(
        f'<note xml:id="{note}" pname="{pname}" oct="4" dur="{dur}"/>'
        for note, pname, dur in notes
    )
    return (
        f'<measure xml:id="{xml_id}" n="{n}"><staff xml:id="{xml_id}s" n="1"><layer '
        f'xml:id="{xml_id}l" n="1">{held}</layer></staff></measure>'
    )


APPARATUS = (
    _HEAD
    + _score(
        "2/4",
        '<measure xml:id="m1" n="1"><staff xml:id="m1s" n="1"><layer xml:id="m1l" n="1">'
        '<app xml:id="app1"><lem xml:id="lem1">'
        '<note xml:id="a1" pname="c" oct="4" dur="2"/></lem><rdg xml:id="rdg1">'
        '<note xml:id="b1" pname="d" oct="4" dur="4"/>'
        '<note xml:id="b2" pname="e" oct="4" dur="4"/></rdg></app>'
        "</layer></staff></measure>"
        '<app xml:id="app2"><lem xml:id="lem2">'
        + _half_bar("m2", 2, ("m2n", "f", 2))
        + '</lem><rdg xml:id="rdg2">'
        + _half_bar("m2r", 2, ("m2rn", "g", 4), ("m2ro", "a", 4))
        + _half_bar("m3r", 3, ("m3rn", "b", 2))
        + "</rdg></app>"
        + _half_bar("m4", 4, ("m4n", "c", 1)),
    )
    + _TAIL
)


#: A ``<choice>`` within a layer and, in the next measure, an ``<app>`` whose ``<rdg>``
#: holds only a direction (``<dir>``), beside an empty ``<lem>``.
CHOICE = (
    _HEAD
    + _score(
        "2/4",
        '<measure xml:id="m1" n="1"><staff xml:id="m1s" n="1"><layer xml:id="m1l" n="1">'
        '<choice xml:id="choice1"><sic xml:id="sic1">'
        '<note xml:id="s1" pname="c" oct="4" dur="2"/></sic><corr xml:id="corr1">'
        '<note xml:id="c1" pname="d" oct="4" dur="4"/>'
        '<note xml:id="c2" pname="e" oct="4" dur="4"/></corr></choice>'
        "</layer></staff></measure>"
        '<measure xml:id="m2" n="2"><staff xml:id="m2s" n="1"><layer xml:id="m2l" n="1">'
        '<note xml:id="m2n" pname="f" oct="4" dur="2"/></layer></staff>'
        '<app xml:id="app3"><lem xml:id="lem3"/><rdg xml:id="rdg3">'
        '<dir xml:id="dir1" staff="1" tstamp="1">dolce</dir></rdg></app></measure>',
    )
    + _TAIL
)


UNNUMBERED = (
    _HEAD
    + _score(
        "2/4",
        _unnumbered_bar("u0", "c", 4)
        + _bar("m1", 1, "d", 'right="dbl"')
        + _unnumbered_bar("ux", "e", 2)
        + _bar("m2", 2, "f"),
    )
    + _TAIL
)

FIXTURES = {
    "basic": BASIC,
    "unnumbered": UNNUMBERED,
    "apparatus": APPARATUS,
    "choice": CHOICE,
    "grace": GRACE,
    "repeat": REPEAT,
    "repeat_endings": REPEAT_ENDINGS,
    "two_movements": TWO_MOVEMENTS,
    "named": NAMED,
    "siblings": SIBLINGS,
    "nested": NESTED,
    "fast": FAST,
    "startid": STARTID,
    "space_first": _spaced(1),
    "space_middle": _spaced(2),
    "space_last": _spaced(3),
    "space_empty": _spaced(2, space=""),
    "space_repeat": SPACE_REPEAT,
    "space_tempo": SPACE_TEMPO,
    "space_tempo_inside": SPACE_TEMPO_INSIDE,
    "space_first_tempo": SPACE_FIRST_TEMPO,
    "duplicate_dynam": DUPLICATE_DYNAM,
    "duplicate_note": DUPLICATE_NOTE,
}

GENERATED_ID = "s3clx4n"
BASIC_SPANS = {
    "r1": (Fraction(0), Fraction(1, 2)),
    "c1a": (Fraction(1, 2), Fraction(3, 2)),
    "c1b": (Fraction(1, 2), Fraction(3, 2)),
    "d1": (Fraction(3, 2), Fraction(9, 4)),
    "d2": (Fraction(9, 4), Fraction(3)),
    "t1": (Fraction(3), Fraction(9, 2)),
    "b1": (Fraction(0), Fraction(3)),
    "b2": (Fraction(3), Fraction(9, 2)),
    "t2": (Fraction(9, 2), Fraction(6)),
    "t3": (Fraction(6), Fraction(9)),
    "r2": (Fraction(9, 2), Fraction(6)),
}


@pytest.fixture(scope="module")
def mei(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    folder = tmp_path_factory.mktemp("verovio")
    paths = {}
    for name, text in FIXTURES.items():
        paths[name] = folder / f"{name}.mei"
        paths[name].write_text(text, encoding="utf-8")
    return paths


@pytest.fixture(scope="module")
def loader(mei: dict[str, Path]) -> VerovioLoader:
    return VerovioLoader.from_file(mei["basic"], seed=0)


#: The first three score timeline ids a loader of seed 0 mints.
SCORE = [f"score:{id_}" for id_ in minted(0, "clt", "clt", "clt")]


@pytest.fixture(scope="module")
def timeline(loader: VerovioLoader) -> ContinuousLogicalTimeline:
    return loader.create_timeline()


@pytest.fixture(scope="module")
def events(timeline: ContinuousLogicalTimeline) -> dict[str, dict]:
    return {row["id"]: row for row in timeline.get_events(include_children=True)}


def _q(cell: dict | None) -> Fraction:
    return Fraction(struct_to_rational(cell))


def _span(row: dict) -> tuple[Fraction, Fraction]:
    return _q(row["start"]), _q(row["end"])


def _fixture_ids(path: Path, tag: str) -> set[str]:
    root = ET.parse(path).getroot()
    return {el.get(XML_ID) for el in root.iter(f"{_MEI_NS}{tag}") if el.get(XML_ID)}


def _generated_id(events: dict[str, dict], mei: dict[str, Path]) -> str:
    notes = {i for i, row in events.items() if row["event_type"] == "ScoreNote"}
    (generated,) = notes - _fixture_ids(mei["basic"], "note")
    return generated


class TestTimeline:
    def test_unnamed_movement_makes_no_child(
        self, timeline: ContinuousLogicalTimeline, events: dict[str, dict]
    ) -> None:
        assert type(timeline) is ContinuousLogicalTimeline
        assert timeline.id == SCORE[0]
        assert str(timeline.unit) == "quarters"
        assert str(timeline.number_type) == "fraction"
        assert timeline.length.value == Fraction(9)
        assert timeline.list_children() == []
        own = [row["id"] for row in timeline.get_events(include_children=False)]
        assert len(own) == 13
        assert set(own) == set(events)

    def test_event_types(self, events: dict[str, dict]) -> None:
        assert Counter(row["event_type"] for row in events.values()) == {
            "ScoreNote": 10,
            "Rest": 2,
            "tempo indication": 1,
        }

    def test_uid_and_name_kept(self, mei: dict[str, Path]) -> None:
        timeline = VerovioLoader.from_file(mei["basic"]).create_timeline(
            uid="fixture", name="Fixture"
        )
        assert (timeline.id, timeline.name) == ("fixture", "Fixture")
        assert timeline.list_children() == []

    def test_options_recorded(self, loader: VerovioLoader) -> None:
        metadata = loader.store.metadata
        assert metadata["verovio_version"] == verovio.toolkit().getVersion()
        assert metadata["verovio_options"] == {"xmlIdChecksum": True, "mdivAll": True}

    def test_from_file_equals_load(
        self, mei: dict[str, Path], events: dict[str, dict]
    ) -> None:
        loaded = VerovioLoader().load(mei["basic"]).create_timeline()
        assert {r["id"]: r for r in loaded.get_events(include_children=True)} == events

    def test_one_score_per_loader(self, mei: dict[str, Path]) -> None:
        with pytest.raises(ValueError, match="reads one source"):
            VerovioLoader().load(mei["basic"], mei["grace"])


class TestMeasuresAreStructure:
    def test_measure_map(self, timeline: ContinuousLogicalTimeline) -> None:
        measures = timeline.measure_map.measures
        assert [m.id for m in measures] == ["m1", "m2"]
        assert [m.name for m in measures] == ["1", "2"]
        assert [m.qstamp for m in measures] == [Fraction(0), Fraction(9, 2)]
        assert [m.actual_length for m in measures] == [Fraction(9, 2)] * 2
        assert {m.time_signature for m in measures} == {"9/8"}

    def test_measures_are_no_events(self, events: dict[str, dict]) -> None:
        assert {"m1", "m2"}.isdisjoint(events)

    def test_no_flow_control(self, timeline: ContinuousLogicalTimeline) -> None:
        registry = timeline.flow_control
        assert (
            len(registry.breaks),
            len(registry.jumps),
            len(registry.jump_targets),
        ) == (
            0,
            0,
            0,
        )
        assert timeline.list_flow_maps() == []


class TestUnnumberedMeasures:
    """A measure without ``@n`` stays unnumbered (README: ``unnumbered.mei``)."""

    @pytest.fixture(scope="class")
    def measure_map(self, mei: dict[str, Path]) -> MeasureMap:
        return VerovioLoader.from_file(mei["unnumbered"]).create_timeline().measure_map

    def test_numbers_and_names_as_stated(self, measure_map: MeasureMap) -> None:
        assert [
            (m.id, m.count, m.number, m.name, m.qstamp, m.actual_length)
            for m in measure_map
        ] == [
            ("u0", 1, None, None, Fraction(0), Fraction(1)),
            ("m1", 2, 1, "1", Fraction(1), Fraction(2)),
            ("ux", 3, None, None, Fraction(3), Fraction(2)),
            ("m2", 4, 2, "2", Fraction(5), Fraction(2)),
        ]

    def test_the_upbeat_states_no_offset(self, measure_map: MeasureMap) -> None:
        upbeat = measure_map[0]
        assert type(upbeat) is IrregularMeasure
        standard = measure_map.with_anacrusis_offsets()[0]
        assert type(standard) is MeasureConstituent
        assert standard.offset_within_measure == Fraction(1)

    def test_floating_measures_count_through(self, measure_map: MeasureMap) -> None:
        floating = FloatingMeasureMap(measure_map)
        positions = [0, Fraction(1, 2), 1, 3, 5, 7]
        assert [floating(x) for x in positions] == [0.5, 0.75, 1.0, 2.0, 3.0, 4.0]

    def test_number_view_reads_the_count(self, measure_map: MeasureMap) -> None:
        numbers = MeasureNumberMap(measure_map)
        assert [numbers(x) for x in (0, 1, 3, 5)] == [1, 1, 3, 2]

    def test_known_issue_rows_number_by_count(self, measure_map: MeasureMap) -> None:
        rows = measure_map.to_rows()
        assert [(r["ID"], r["number"], r["name"]) for r in rows] == [
            ("u0", 1, "1"),
            ("m1", 1, "1"),
            ("ux", 3, "3"),
            ("m2", 2, "2"),
        ]


def _structure_tree(timeline: Timeline, offset: object = None) -> list[tuple]:
    """Each timeline of the tree: id, name, offset, length and lock, depth first."""
    nodes = [(timeline.id, timeline.name, offset, timeline.length, timeline.is_locked)]
    for child_id in timeline.list_children():
        child = timeline.get_child(child_id)
        nodes += _structure_tree(child, timeline.get_child_offset(child_id))
    return nodes


class TestWithoutEvents:
    """``create_timeline(events=False)`` (README: "Without events")."""

    @pytest.mark.parametrize(
        ("name", "n_events"), [("basic", 13), ("unnumbered", 4), ("named", 2)]
    )
    def test_the_structure_without_the_events(
        self, mei: dict[str, Path], name: str, n_events: int
    ) -> None:
        full = VerovioLoader.from_file(mei[name], seed=0).create_timeline()
        bare = VerovioLoader.from_file(mei[name], seed=0).create_timeline(events=False)
        assert len(full.get_events(include_children=True)) == n_events
        assert len(bare.get_events(include_children=True)) == 0
        assert _structure_tree(bare) == _structure_tree(full)
        assert bare.measure_map == full.measure_map
        assert bare.n_conversion_maps == full.n_conversion_maps == 1


class TestIdsAndOnsets:
    def test_note_ids_verbatim(
        self, events: dict[str, dict], mei: dict[str, Path]
    ) -> None:
        notes = {i for i, row in events.items() if row["event_type"] == "ScoreNote"}
        assert notes == _fixture_ids(mei["basic"], "note") | {
            _generated_id(events, mei)
        }
        rests = {i for i, row in events.items() if row["event_type"] == "Rest"}
        assert rests == {"r1", "r2"}
        assert all(row["notated_id"] == i for i, row in events.items())

    def test_generated_id_reproducible(
        self, events: dict[str, dict], mei: dict[str, Path]
    ) -> None:
        again = VerovioLoader.from_file(mei["basic"]).create_timeline()
        rows = {row["id"]: row for row in again.get_events(include_children=True)}
        assert _generated_id(rows, mei) == _generated_id(events, mei)

    @on_pinned_version
    def test_generated_id_pinned(
        self, events: dict[str, dict], mei: dict[str, Path]
    ) -> None:
        assert _generated_id(events, mei) == GENERATED_ID

    def test_spans_exact(self, events: dict[str, dict], mei: dict[str, Path]) -> None:
        spans = {**BASIC_SPANS, _generated_id(events, mei): (Fraction(6), Fraction(9))}
        assert {
            i: _span(row)
            for i, row in events.items()
            if row["temporal_type"] == "interval"
        } == spans

    def test_duplet_cell(self, events: dict[str, dict]) -> None:
        cell = events["d2"]["start"]
        assert (cell["numerator"], cell["denominator"]) == (9, 4)

    def test_measure_offsets(self, events: dict[str, dict]) -> None:
        assert _q(events["t2"]["mc_onset"]) == Fraction(0)
        assert _q(events["t3"]["mc_onset"]) == Fraction(3, 2)
        assert {row.get("mn_onset") for row in events.values()} == {None}

    def test_tempo_indication(self, events: dict[str, dict]) -> None:
        tempo = events["tempo1"]
        assert tempo["event_type"] == "tempo indication"
        assert tempo["text"] == "Andante très expressif"
        assert tempo["temporal_type"] == "instant"
        assert _q(tempo["start"]) == Fraction(0)

    def test_key_query_reaches_the_child(
        self, timeline: ContinuousLogicalTimeline
    ) -> None:
        coordinate = timeline.get_coordinate_for("d2")
        assert coordinate.value == Fraction(9, 4)
        assert isinstance(coordinate.value, Fraction)


class TestTies:
    def test_tie_marks(self, events: dict[str, dict]) -> None:
        marks = {
            i: row["tie"]
            for i, row in events.items()
            if row["event_type"] == "ScoreNote"
        }
        assert {i: mark for i, mark in marks.items() if mark} == {
            "t1": "i",
            "t2": "t",
            "t3": "i",
        }

    def test_dangling_tie(self, events: dict[str, dict], loader: VerovioLoader) -> None:
        assert _q(events["t3"]["end"]) == Fraction(9)
        assert "outside" not in events
        assert loader.store.metadata["dangling_ties"] == ["tie2"]

    def test_dangling_tie_logged(
        self, mei: dict[str, Path], caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(
            logging.WARNING, logger="timetoalign.loader.score.verovio"
        ):
            VerovioLoader.from_file(mei["basic"])
        assert [r.getMessage().split(" in ")[0] for r in caplog.records] == [
            "Tie 'tie2'"
        ]


class TestStartIdAndTriplet:
    @pytest.fixture(scope="class")
    def startid(self, mei: dict[str, Path]) -> dict[str, dict]:
        timeline = VerovioLoader.from_file(mei["startid"]).create_timeline()
        return {row["id"]: row for row in timeline.get_events(include_children=True)}

    def test_triplet_thirds(self, startid: dict[str, dict]) -> None:
        assert {i: _span(startid[i]) for i in ("u1", "u2", "u3")} == {
            "u1": (Fraction(2), Fraction(7, 3)),
            "u2": (Fraction(7, 3), Fraction(8, 3)),
            "u3": (Fraction(8, 3), Fraction(3)),
        }
        start, offset = startid["u2"]["start"], startid["u2"]["mc_onset"]
        assert (start["numerator"], start["denominator"]) == (7, 3)
        assert (offset["numerator"], offset["denominator"]) == (1, 3)

    def test_tempo_on_a_chord(self, startid: dict[str, dict]) -> None:
        assert startid["tc"]["text"] == "Allegro"
        assert _q(startid["tc"]["start"]) == _q(startid["ch1a"]["start"]) == 1

    def test_tempo_on_a_note(self, startid: dict[str, dict]) -> None:
        assert startid["tn"]["text"] == "Meno mosso"
        assert _q(startid["tn"]["start"]) == Fraction(7, 3)
        assert _q(startid["tn"]["mc_onset"]) == Fraction(1, 3)

    def test_chord_ids(self, startid: dict[str, dict]) -> None:
        chords = {i: row["chord_id"] for i, row in startid.items() if row["chord_id"]}
        assert chords == {"ch1a": "ch1", "ch1b": "ch1"}


class TestStaffAndPitch:
    def test_cross_staff_chord(self, events: dict[str, dict]) -> None:
        for xml_id in ("c1a", "c1b"):
            row = events[xml_id]
            assert (row["staff"], row["voice"], row["chord_id"]) == (2, 1, "c1")
        assert (events["r1"]["staff"], events["r1"]["voice"]) == (1, 1)
        chords = {i: row["chord_id"] for i, row in events.items() if row["chord_id"]}
        assert chords == {"c1a": "c1", "c1b": "c1"}

    def test_rows_read_as_score_notes(self, events: dict[str, dict]) -> None:
        axis = {"unit": "quarters", "number_type": "fraction"}
        notes = {i: ScoreNote.from_row(events[i], **axis) for i in ("c1a", "c1b", "r1")}
        assert {i: (n.staff, n.voice) for i, n in notes.items()} == {
            "c1a": (2, 1),
            "c1b": (2, 1),
            "r1": (1, 1),
        }
        assert (notes["c1a"].is_rest, notes["r1"].is_rest) == (False, True)
        plain = Note.from_row(events["c1a"], **axis)
        assert type(plain) is Note
        assert plain.model_dump() == notes["c1a"].model_dump(exclude={"voice", "staff"})

    def test_spelling(self, events: dict[str, dict], mei: dict[str, Path]) -> None:
        flat = events["c1b"]
        assert flat["name"] == "A♭3"
        assert flat["specific_pitch"] == {"fifths": -4, "octave": 3}
        assert "cents" not in flat
        assert flat["midi"] == 56
        sharp = events[_generated_id(events, mei)]
        assert (sharp["name"], sharp["midi"]) == ("F♯3", 54)

    def test_midi_matches_spelling(self, events: dict[str, dict]) -> None:
        notes = [row for row in events.values() if row["event_type"] == "ScoreNote"]
        for row in notes:
            pitch = row["specific_pitch"]
            # The letter of a line-of-fifths position and its accidentals.
            letter, signs = (
                "FCGDAEB"[(pitch["fifths"] + 1) % 7],
                (pitch["fifths"] + 1) // 7,
            )
            spelled = 12 * (pitch["octave"] + 1) + _STEP_SEMITONES[letter]
            assert spelled + signs == row["midi"], row["id"]
        assert set("".join(row["name"] for row in notes)) <= set("ABCDEFG0123456789♯♭")


class TestPhysicalTimeline:
    @pytest.fixture(scope="class")
    def physical(self, mei: dict[str, Path]) -> ContinuousPhysicalTimeline:
        loader = VerovioLoader.from_file(mei["basic"], seed=0)
        return loader.create_physical_timeline()

    def test_root(self, physical: ContinuousPhysicalTimeline) -> None:
        assert type(physical) is ContinuousPhysicalTimeline
        # The call mints its C-Map's id first, then the timeline's.
        assert physical.id == "rendered:" + minted(0, "cmap", "cpt")[1]
        assert str(physical.unit) == "seconds"
        assert str(physical.number_type) == "fraction"
        assert physical.length.value == Fraction(9, 2)
        assert physical.meta == {"provenance": "verovio_rendered"}
        assert physical.list_children() == []
        assert physical.measure_map is None

    def test_events_at_half_their_quarters(
        self,
        physical: ContinuousPhysicalTimeline,
        events: dict[str, dict],
    ) -> None:
        seconds = {row["id"]: row for row in physical.get_events(include_children=True)}
        assert set(seconds) == set(events)
        assert {row.get("mc_onset") for row in seconds.values()} == {None}
        assert {row["mc"] for row in seconds.values()} == {1, 2}
        for xml_id, row in events.items():
            assert _q(seconds[xml_id]["start"]) == _q(row["start"]) / 2, xml_id
            if row["temporal_type"] == "interval":
                assert _q(seconds[xml_id]["end"]) == _q(row["end"]) / 2, xml_id
        assert _span(seconds["d2"]) == (Fraction(9, 8), Fraction(3, 2))

    def test_conversion_maps(
        self,
        timeline: ContinuousLogicalTimeline,
        physical: ContinuousPhysicalTimeline,
    ) -> None:
        forward = timeline.get_conversion_map("seconds")
        inverse = physical.get_conversion_map("quarters")
        assert (timeline.n_conversion_maps, physical.n_conversion_maps) == (1, 1)
        for value, expected in (
            (forward(Fraction(9, 4)), Fraction(9, 8)),
            (inverse(Fraction(9, 8)), Fraction(9, 4)),
        ):
            assert (type(value), value) == (Fraction, expected)

    def test_conversion_maps_exact_between_anchors(self, mei: dict[str, Path]) -> None:
        loader = VerovioLoader.from_file(mei["two_movements"])
        forward = loader.create_timeline().get_conversion_map("seconds")
        inverse = loader.create_physical_timeline().get_conversion_map("quarters")
        pairs = [
            (Fraction(4), Fraction(2)),
            (Fraction(10, 3), Fraction(5, 3)),
            (Fraction(13, 3), Fraction(7, 3)),
        ]
        for quarters, seconds in pairs:
            assert (type(forward(quarters)), forward(quarters)) == (Fraction, seconds)
            assert (type(inverse(seconds)), inverse(seconds)) == (Fraction, quarters)

    def test_attach_cmap_false(self, mei: dict[str, Path]) -> None:
        loader = VerovioLoader.from_file(mei["basic"])
        assert loader.create_timeline(attach_cmap=False).n_conversion_maps == 0
        assert loader.create_physical_timeline(attach_cmap=False).n_conversion_maps == 0

    def test_coinciding_tstamps(self, mei: dict[str, Path]) -> None:
        fast = VerovioLoader.from_file(mei["fast"])
        assert fast.create_timeline().length.value == Fraction(2)
        with pytest.raises(ValueError, match="one tstamp") as raised:
            fast.create_physical_timeline()
        assert "('0', '1/64', '0')" in str(raised.value)
        assert "('1/32', '3/64', '1/1000')" in str(raised.value)


_SPACE_CASES = {
    # fixture: (measure holding the <mSpace>, onsets of x1 x2 y1 z1 w1 w2, first note after it)
    "space_first": (1, (3, 4, 3, 6, 6, 8), ("x1", Fraction(3, 2))),
    "space_middle": (2, (0, 1, 0, 6, 6, 8), ("z1", Fraction(3))),
    "space_last": (3, (0, 1, 0, 3, 3, 5), None),
}


class TestMeasureSpaces:
    @pytest.mark.parametrize("name", list(_SPACE_CASES))
    def test_measure_lasts_its_meter(self, mei: dict[str, Path], name: str) -> None:
        loader = VerovioLoader.from_file(mei[name])
        timeline = loader.create_timeline()
        assert timeline.length.value == Fraction(9)
        measures = timeline.measure_map.measures
        assert [m.id for m in measures] == ["m1", "m2", "m3"]
        assert [m.name for m in measures] == ["1", "2", "3"]
        assert [m.qstamp for m in measures] == [Fraction(0), Fraction(3), Fraction(6)]
        assert [m.actual_length for m in measures] == [Fraction(3)] * 3
        assert {m.time_signature for m in measures} == {"3/4"}
        assert loader.store.metadata["omitted_measures"] == []

    @pytest.mark.parametrize("name", list(_SPACE_CASES))
    def test_only_the_notes_of_the_other_measures(
        self, mei: dict[str, Path], name: str
    ) -> None:
        at, onsets, _ = _SPACE_CASES[name]
        rows = VerovioLoader.from_file(mei[name]).create_timeline().get_events()
        assert {row["event_type"] for row in rows} == {"ScoreNote"}
        assert {row["id"]: _q(row["start"]) for row in rows} == dict(
            zip(("x1", "x2", "y1", "z1", "w1", "w2"), map(Fraction, onsets))
        )
        assert {f"sp{at}a", f"sp{at}b"}.isdisjoint(row["id"] for row in rows)

    @pytest.mark.parametrize("name", list(_SPACE_CASES))
    def test_seconds_move_by_the_measure(self, mei: dict[str, Path], name: str) -> None:
        _, _, after = _SPACE_CASES[name]
        loader = VerovioLoader.from_file(mei[name])
        physical = loader.create_physical_timeline()
        assert physical.length.value == Fraction(9, 2)
        assert loader.create_quarters_to_seconds_map()(Fraction(6)) == Fraction(3)
        if after is not None:
            starts = {row["id"]: _q(row["start"]) for row in physical.get_events()}
            assert starts[after[0]] == after[1]

    def test_measure_without_content_raises(self, mei: dict[str, Path]) -> None:
        with pytest.raises(ValueError, match=r"without one: \['m2'\]"):
            VerovioLoader.from_file(mei["space_empty"])


def _without_parse(loader: VerovioLoader) -> list[dict]:
    """The store's measure rows but their ``parse_id``, a run's own."""
    return [
        {key: value for key, value in row.items() if key != "parse_id"}
        for row in loader.store.measures
    ]


def _measures(timeline: ContinuousLogicalTimeline) -> list[tuple]:
    return [
        (m.id, m.name, m.qstamp, m.actual_length, m.time_signature)
        for m in timeline.measure_map.measures
    ]


def _starts(timeline: ContinuousLogicalTimeline | ContinuousPhysicalTimeline) -> dict:
    return {row["id"]: _q(row["start"]) for row in timeline.get_events()}


class TestMeasureSpaceRepeated:
    @pytest.fixture(scope="class")
    def repeat(self, mei: dict[str, Path]) -> VerovioLoader:
        return VerovioLoader.from_file(mei["space_repeat"])

    def test_played_in_every_pass(self, repeat: VerovioLoader) -> None:
        timeline = repeat.create_timeline()
        assert timeline.length.value == Fraction(10)
        assert _measures(timeline) == [
            (xml_id, name, Fraction(2 * i), Fraction(2), "2/4")
            for i, (xml_id, name) in enumerate(
                [
                    ("m1", "1"),
                    ("m2", "2"),
                    ("m1-rend2", "1"),
                    ("m2-rend2", "2"),
                    ("m3", "3"),
                ]
            )
        ]
        assert _starts(timeline) == {
            "m1n": Fraction(0),
            "m1n-rend2": Fraction(4),
            "m3n": Fraction(8),
        }
        assert {row["event_type"] for row in timeline.get_events()} == {"ScoreNote"}
        assert repeat.store.metadata["omitted_measures"] == []

    def test_printed_table(self, repeat: VerovioLoader) -> None:
        rows = list(repeat.store.measures)
        assert [(r["id"], _q(r["start"]), _q(r["duration"])) for r in rows] == [
            ("m1", Fraction(0), Fraction(2)),
            ("m2", Fraction(2), Fraction(2)),
            ("m3", Fraction(4), Fraction(2)),
        ]
        assert _flow(repeat) == [1, 2, 1, 2, 3]

    def test_seconds(self, repeat: VerovioLoader) -> None:
        physical = repeat.create_physical_timeline()
        assert physical.length.value == Fraction(5)
        assert _starts(physical)["m3n"] == Fraction(4)

    def test_unexpanded_reading(
        self, mei: dict[str, Path], repeat: VerovioLoader
    ) -> None:
        loader = VerovioLoader.from_file(
            mei["space_repeat"], options={"expandNever": True}
        )
        timeline = loader.create_timeline()
        assert timeline.length.value == Fraction(6)
        assert _measures(timeline) == [
            ("m1", "1", Fraction(0), Fraction(2), "2/4"),
            ("m2", "2", Fraction(2), Fraction(2), "2/4"),
            ("m3", "3", Fraction(4), Fraction(2), "2/4"),
        ]
        assert _starts(timeline) == {"m1n": Fraction(0), "m3n": Fraction(4)}
        assert _without_parse(loader) == _without_parse(repeat)
        assert loader.store.measures.table.column("locator").to_pylist() == [
            [{"name": "xml:id", "value": "m1"}, {"name": "key", "value": "1"}],
            steps("xml:id=m2, key=2"),
            steps("xml:id=m3, key=3"),
        ]


_TEMPO_CASES = {
    # fixture: (onsets in quarters, onsets in seconds, physical length)
    "space_tempo": (
        {"m1n": 0, "t1": 0, "m3n": 4, "t3": 4},
        {"m1n": 0, "t1": 0, "m3n": 4, "t3": 4},
        5,
    ),
    "space_tempo_inside": (
        {"m1n": 0, "t1": 0, "t2": 2, "m3n": 4, "t3": 4},
        {"m1n": 0, "t1": 0, "t2": 2, "m3n": 6, "t3": 6},
        7,
    ),
    "space_first_tempo": ({"m2n": 2, "t2": 2}, {"m2n": 2, "t2": 2}, 3),
}


class TestMeasureSpaceTempo:
    @pytest.mark.parametrize("name", list(_TEMPO_CASES))
    def test_played_at_its_own_tempo(self, mei: dict[str, Path], name: str) -> None:
        quarters, seconds, length = _TEMPO_CASES[name]
        loader = VerovioLoader.from_file(mei[name])
        timeline = loader.create_timeline()
        bars = len(timeline.measure_map.measures)
        assert timeline.length.value == Fraction(2 * bars)
        assert [(m.qstamp, m.actual_length) for m in timeline.measure_map.measures] == [
            (Fraction(2 * i), Fraction(2)) for i in range(bars)
        ]
        assert _starts(timeline) == {k: Fraction(v) for k, v in quarters.items()}
        physical = loader.create_physical_timeline()
        assert physical.length.value == Fraction(length)
        assert _starts(physical) == {k: Fraction(v) for k, v in seconds.items()}

    def test_conversion_map(self, mei: dict[str, Path]) -> None:
        cmap = VerovioLoader.from_file(
            mei["space_tempo"]
        ).create_quarters_to_seconds_map()
        assert (cmap(Fraction(2)), cmap(Fraction(4))) == (Fraction(2), Fraction(4))


class TestGraceNotesAsVerovioPlacesThem:
    @pytest.fixture(scope="class")
    def grace(self, mei: dict[str, Path]) -> dict[str, dict]:
        timeline = VerovioLoader.from_file(mei["grace"]).create_timeline()
        return {row["id"]: row for row in timeline.get_events(include_children=True)}

    def test_spans(self, grace: dict[str, dict]) -> None:
        third = Fraction(15, 256)
        assert {i: _span(row) for i, row in grace.items()} == {
            "a1": (Fraction(0), Fraction(1)),
            "g1": (1 - third, Fraction(1)),
            "p1": (Fraction(1), Fraction(2)),
            "g2": (Fraction(2), Fraction(3)),
            "p2": (Fraction(3), Fraction(4)),
            "g3": (Fraction(4), 4 + third),
            "p3": (4 + third, Fraction(6)),
            "ch1a": (Fraction(6), Fraction(8)),
            "ch1b": (6 + third, Fraction(8)),
            "ch1c": (6 + 2 * third, Fraction(8)),
        }

    def test_seconds_exact(self, mei: dict[str, Path]) -> None:
        physical = VerovioLoader.from_file(mei["grace"]).create_physical_timeline()
        rows = {row["id"]: row for row in physical.get_events(include_children=True)}
        # 241/256 quarter at 500 ms per quarter is 470.7 ms, which Verovio rounds.
        assert _span(rows["g1"]) == (Fraction(471, 1000), Fraction(1, 2))
        assert _q(rows["p3"]["start"]) == Fraction(2029, 1000)

    def test_grace_field(self, grace: dict[str, dict]) -> None:
        assert {i: row["grace"] for i, row in grace.items() if row["grace"]} == {
            "g1": "unacc",
            "g2": "acc",
            "g3": "unacc",
        }


class TestRepeats:
    @pytest.fixture(scope="class")
    def repeat(self, mei: dict[str, Path]) -> VerovioLoader:
        return VerovioLoader.from_file(mei["repeat"])

    @pytest.fixture(scope="class")
    def rendered(self, repeat: VerovioLoader) -> ContinuousLogicalTimeline:
        return repeat.create_timeline()

    def test_rendered_events(self, rendered: ContinuousLogicalTimeline) -> None:
        rows = rendered.get_events(include_children=True)
        assert rendered.length.value == Fraction(10)
        assert {row["id"]: (_q(row["start"]), row["notated_id"]) for row in rows} == {
            "m1n": (Fraction(0), "m1n"),
            "m2n": (Fraction(2), "m2n"),
            "m1n-rend2": (Fraction(4), "m1n"),
            "m2n-rend2": (Fraction(6), "m2n"),
            "m3n": (Fraction(8), "m3n"),
            "tp1": (Fraction(1), "tp1"),
            "tp1-rend2": (Fraction(5), "tp1"),
        }

    def test_rendered_measure_map(self, rendered: ContinuousLogicalTimeline) -> None:
        measures = rendered.measure_map.measures
        assert [m.id for m in measures] == ["m1", "m2", "m1-rend2", "m2-rend2", "m3"]
        assert [m.name for m in measures] == ["1", "2", "1", "2", "3"]
        assert {m.time_signature for m in measures} == {"2/4"}
        assert [m.qstamp for m in measures] == [Fraction(2 * i) for i in range(5)]
        registry = rendered.flow_control
        assert (
            len(registry.breaks),
            len(registry.jumps),
            len(registry.jump_targets),
        ) == (
            0,
            0,
            0,
        )

    def test_stated_flow_map(
        self,
        repeat: VerovioLoader,
        rendered: ContinuousLogicalTimeline,
        mei: dict[str, Path],
    ) -> None:
        assert rendered.list_flow_maps() == []
        unexpanded = VerovioLoader.from_file(
            mei["repeat"], options={"expandNever": True}
        )
        printed = unexpanded.create_timeline()
        assert unexpanded.create_stated_flow_map(printed) is None

        stated = repeat.create_stated_flow_map(printed)
        assert [str(region.as_interval) for region in stated.regions] == [
            "[0, 4) quarters",
            "[0, 6) quarters",
        ]
        flow_map = stated.flow_map
        assert printed.list_flow_maps() == [flow_map.id]
        assert flow_map.chunks == tuple(region.id for region in stated.regions)
        assert flow_map.convention is None
        assert [entry.to_dict() for entry in flow_map.provenance] == [
            {"method": "imported"}
        ]
        resolved = flow_map.resolve(printed)
        assert [
            (c.source.start.value, c.source.end.value, c.start.value)
            for c in resolved.chunks
        ] == [
            (Fraction(0), Fraction(4), Fraction(0)),
            (Fraction(0), Fraction(6), Fraction(4)),
        ]
        assert [c.value for c in resolved.unfold(1)] == [Fraction(1), Fraction(5)]
        assert resolved.fold(5).value == Fraction(1)
        assert resolved.length == rendered.length
        # The printed score's own signs play the same flow.
        assert stated.differs_at is None

        with pytest.raises(ValueError, match="are not the printed measures"):
            repeat.create_stated_flow_map(rendered)
        assert rendered.list_flow_maps() == []

    def test_printed_table_unfolds_to_verovio_order(
        self, repeat: VerovioLoader
    ) -> None:
        rows = list(repeat.store.measures)
        assert [(r["id"], _q(r["start"])) for r in rows] == [
            ("m1", Fraction(0)),
            ("m2", Fraction(2)),
            ("m3", Fraction(4)),
        ]
        assert [(r["start_repeat"], r["end_repeat"]) for r in rows] == [
            (True, False),
            (False, True),
            (False, False),
        ]
        assert _flow(repeat) == [1, 2, 1, 2, 3]

    def test_expand_never(self, mei: dict[str, Path]) -> None:
        loader = VerovioLoader.from_file(mei["repeat"], options={"expandNever": True})
        timeline = loader.create_timeline()
        rows = timeline.get_events(include_children=True)
        assert sorted(row["id"] for row in rows) == ["m1n", "m2n", "m3n", "tp1"]
        assert [m.id for m in timeline.measure_map.measures] == ["m1", "m2", "m3"]
        assert len(timeline.flow_control.jumps) == 1
        assert timeline.list_flow_maps() == []
        assert loader.store.metadata["verovio_options"] == {
            "expandNever": True,
            "xmlIdChecksum": True,
            "mdivAll": True,
        }

    def test_omitted_endings_read_unexpanded(
        self, mei: dict[str, Path], caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(
            logging.WARNING, logger="timetoalign.loader.score.verovio"
        ):
            loader = VerovioLoader.from_file(mei["repeat_endings"])
        assert loader.store.metadata["omitted_measures"] == ["m4", "m5"]
        assert ["leaves out 2 printed" in r.getMessage() for r in caplog.records] == [
            True
        ]
        rows = list(loader.store.measures)
        assert [(r["id"], _q(r["start"]), _q(r["duration"])) for r in rows] == [
            (f"m{mc}", Fraction(2 * mc - 2), Fraction(2)) for mc in range(1, 6)
        ]
        timeline = loader.create_timeline()
        assert timeline.length.value == Fraction(10)
        assert [m.id for m in timeline.measure_map.measures] == [
            "m1",
            "m2",
            "m1-rend2",
            "m2-rend2",
            "m3",
        ]
        events = timeline.get_events(include_children=True)
        assert sorted(row["id"] for row in events) == [
            "m1n",
            "m1n-rend2",
            "m2n",
            "m2n-rend2",
            "m3n",
        ]
        located = {
            row["id"]: row["locator"] for row in timeline.registry.table.to_pylist()
        }
        assert {key: located[key] for key in ("m1n", "m1n-rend2", "m3n")} == {
            "m1n": steps("xml:id=m1n, key=m1n"),
            "m1n-rend2": steps("xml:id=m1n-rend2, key=m1n"),
            "m3n": steps("xml:id=m3n, key=m3n"),
        }
        assert _flow(loader) == [1, 2, 1, 2, 3, 4, 3, 5]
        notated = VerovioLoader.from_file(
            mei["repeat_endings"], options={"expandNever": True}
        )
        assert notated.store.metadata["omitted_measures"] == []
        assert _without_parse(notated) == _without_parse(loader)
        assert notated.store.measures.table.column("locator").to_pylist() == [
            steps(f"xml:id=m{n}, key={n}") for n in range(1, 6)
        ]

    def test_expand_always_refused(self, mei: dict[str, Path]) -> None:
        with pytest.raises(ValueError, match="expandAlways"):
            VerovioLoader.from_file(mei["repeat"], options={"expandAlways": True})


def _flow(loader: VerovioLoader) -> list[int]:
    """Return the MC sequence that the printed table's flow control plays.

    The timeline of an expanded rendering is unfolded and holds no flow
    control, so the elements are written from the printed table here.
    """
    measure_map = loader._measure_map()
    registry = FlowControlRegistry(unit="quarters")
    registry.add_all(loader._flow_control_elements(measure_map, "printed"))
    played = play(registry, measure_map.total_actual_length)
    return [
        mc
        for row in measure_ranges(played.runs, measure_map)
        for mc in range(row.start, row.end)
    ]


class TestMovements:
    @pytest.fixture
    def movements(self, mei: dict[str, Path]) -> VerovioLoader:
        return VerovioLoader.from_file(mei["two_movements"], seed=0)

    def test_children(self, movements: VerovioLoader) -> None:
        root = movements.create_timeline()
        assert root.length.value == Fraction(7)
        assert [root.id, *root.list_children()] == SCORE
        first, second = (root.get_child(c) for c in root.list_children())
        assert (first.name, first.length.value) == ("I", Fraction(4))
        assert (second.name, second.length.value) == ("II", Fraction(3))
        assert first.meta == {
            "count": 1,
            "xml_id": "mov1",
            "n": "1",
            "label": "I",
            "element": "mdiv",
        }
        assert second.meta == {
            "count": 2,
            "xml_id": "mov2",
            "n": "2",
            "label": "II",
            "element": "mdiv",
        }
        assert root.get_coordinate_for("n4").value == Fraction(4)
        assert second.get_coordinate_for("n4").value == Fraction(0)
        assert {row["id"] for row in second.get_events(include_children=False)} == {
            "n4",
            "t2",
        }

    def test_root_structure_serves_the_children(self, movements: VerovioLoader) -> None:
        root = movements.create_timeline(uid="score")
        assert [m.qstamp for m in root.measure_map.measures] == [
            Fraction(0),
            Fraction(2),
            Fraction(4),
        ]
        table = root.get_timestamp_table(format="dataframe")
        assert table.loc["n4", "quarters_to_seconds (seconds)"] == 2
        assert root.list_children() == SCORE[:2]
        child = root.get_child(SCORE[1])
        assert (child.measure_map, child.n_conversion_maps) == (None, 0)

    def test_physical_children(self, movements: VerovioLoader) -> None:
        physical = movements.create_physical_timeline(uid="rendered")
        assert physical.length.value == Fraction(5)
        children = [f"rendered:{id_}" for id_ in minted(0, "cmap", "cpt", "cpt")[1:]]
        assert physical.list_children() == children
        second = physical.get_child(children[1])
        assert physical.get_coordinate_for("n4").value == Fraction(2)
        assert second.length.value == Fraction(3)

    def test_selected_movement(self, mei: dict[str, Path]) -> None:
        loader = VerovioLoader.from_file(
            mei["two_movements"], options={"mdivXPathQuery": "./mdiv[2]"}, seed=0
        )
        root = loader.create_timeline()
        assert root.list_children() == [SCORE[1]]
        assert root.get_child(SCORE[1]).meta["count"] == 2
        assert root.length.value == Fraction(3)
        assert root.get_coordinate_for("n4").value == Fraction(0)

    def test_nested_movements(self) -> None:
        path = PARANGONAR_DIR / "Beethoven_Eroica_op35-cpjku" / "score.mei"
        root = VerovioLoader.from_file(path, seed=0).create_timeline()
        assert root.length.value == Fraction(129, 2)
        assert root.list_children() == [SCORE[1]]
        inner = root.get_child(SCORE[1])
        assert (inner.name, inner.list_children()) == ("Var. XIV.", [])
        assert inner.meta == {
            "count": 2,
            "xml_id": "Var_14",
            "n": "18",
            "label": "Var. XIV.",
            "element": "mdiv",
        }
        assert root.get_child_offset(SCORE[1]).value == 0
        assert inner.length.value == Fraction(129, 2)
        assert len(list(root.get_events(include_children=False))) == 0
        assert Counter(
            row["event_type"] for row in inner.get_events(include_children=False)
        ) == {"ScoreNote": 297, "Rest": 36, "tempo indication": 2}
        assert len(root.measure_map.measures) == 33


def _tree(timeline: ContinuousLogicalTimeline) -> dict:
    """Return each timeline of the tree with its name, meta, offset, length and events.

    Events are ``{id: position on that timeline}``; children nest under ``children``.
    """
    return {
        "name": timeline.name,
        "length": timeline.length.value,
        "events": {
            row["id"]: _q(row["start"])
            for row in timeline.get_events(include_children=False)
        },
        "children": {
            child_id: {
                "offset": timeline.get_child_offset(child_id).value,
                "meta": timeline.get_child(child_id).meta,
                **_tree(timeline.get_child(child_id)),
            }
            for child_id in timeline.list_children()
        },
    }


def _root_positions(timeline: ContinuousLogicalTimeline) -> dict[str, Fraction]:
    """Return every event of the tree at its position on the root."""
    return {
        row["id"]: timeline.get_coordinate_for(row["id"]).value
        for row in timeline.get_events(include_children=True)
    }


class TestNamedMovements:
    """Only a named ``<mdiv>`` (``@label``) is a child (validation logic: README.md)."""

    def test_named_single(self, mei: dict[str, Path]) -> None:
        loader = VerovioLoader.from_file(mei["named"], seed=0)
        root = loader.create_timeline()
        assert _tree(root) == {
            "name": SCORE[0],
            "length": Fraction(4),
            "events": {},
            "children": {
                SCORE[1]: {
                    "offset": Fraction(0),
                    "meta": {
                        "count": 1,
                        "xml_id": "solo",
                        "label": "Rondo",
                        "element": "mdiv",
                    },
                    "name": "Rondo",
                    "length": Fraction(4),
                    "events": {"m1n": Fraction(0), "m2n": Fraction(2)},
                    "children": {},
                }
            },
        }
        physical = loader.create_physical_timeline()
        (child_id,) = physical.list_children()
        child = physical.get_child(child_id)
        assert (child.name, child.length.value) == ("Rondo", Fraction(2))
        assert child.meta["element"] == "mdiv"

    def test_named_and_unnamed_siblings(self, mei: dict[str, Path]) -> None:
        root = VerovioLoader.from_file(mei["siblings"], seed=0).create_timeline()
        assert _tree(root) == {
            "name": SCORE[0],
            "length": Fraction(6),
            "events": {"m3n": Fraction(4)},
            "children": {
                SCORE[1]: {
                    "offset": Fraction(0),
                    "meta": {
                        "count": 1,
                        "xml_id": "first",
                        "label": "I",
                        "element": "mdiv",
                    },
                    "name": "I",
                    "length": Fraction(4),
                    "events": {"m1n": Fraction(0), "m2n": Fraction(2)},
                    "children": {},
                }
            },
        }
        assert _root_positions(root) == {
            "m1n": Fraction(0),
            "m2n": Fraction(2),
            "m3n": Fraction(4),
        }

    def test_named_nested_in_unnamed(self, mei: dict[str, Path]) -> None:
        root = VerovioLoader.from_file(mei["nested"], seed=0).create_timeline()
        assert _tree(root) == {
            "name": SCORE[0],
            "length": Fraction(8),
            "events": {"m4n": Fraction(6)},
            "children": {
                SCORE[1]: {
                    "offset": Fraction(0),
                    "meta": {
                        "count": 2,
                        "xml_id": "set",
                        "label": "Variationen",
                        "element": "mdiv",
                    },
                    "name": "Variationen",
                    "length": Fraction(6),
                    "events": {"m3n": Fraction(4)},
                    "children": {
                        SCORE[2]: {
                            "offset": Fraction(0),
                            "meta": {
                                "count": 4,
                                "xml_id": "v1",
                                "label": "Var. 1",
                                "element": "mdiv",
                            },
                            "name": "Var. 1",
                            "length": Fraction(4),
                            "events": {"m1n": Fraction(0), "m2n": Fraction(2)},
                            "children": {},
                        }
                    },
                }
            },
        }
        assert _root_positions(root) == {
            "m1n": Fraction(0),
            "m2n": Fraction(2),
            "m3n": Fraction(4),
            "m4n": Fraction(6),
        }


class TestEditorialAlternatives:
    """The loader reads the alternatives Verovio renders and no other."""

    #: The measure map of ``choice.mei``, whichever child of its ``<choice>`` is rendered.
    _CHOICE_MEASURES = [
        ("m1", "1", Fraction(0), Fraction(2)),
        ("m2", "2", Fraction(2), Fraction(2)),
    ]

    @staticmethod
    def _read(
        path: Path, **options: object
    ) -> tuple[VerovioLoader, ContinuousLogicalTimeline]:
        loader = VerovioLoader(options=dict(options)).load(path)
        return loader, loader.create_timeline()

    @staticmethod
    def _spans(
        timeline: ContinuousLogicalTimeline,
    ) -> dict[str, tuple[Fraction, Fraction]]:
        return {row["id"]: _span(row) for row in timeline.get_events()}

    def test_the_lem_by_default(self, mei: dict[str, Path]) -> None:
        loader, timeline = self._read(mei["apparatus"])
        assert [
            (m.id, m.name, m.qstamp, m.actual_length) for m in timeline.measure_map
        ] == [
            ("m1", "1", Fraction(0), Fraction(2)),
            ("m2", "2", Fraction(2), Fraction(2)),
            ("m4", "4", Fraction(4), Fraction(4)),
        ]
        assert timeline.length.value == Fraction(8)
        assert self._spans(timeline) == {
            "a1": (Fraction(0), Fraction(2)),
            "m2n": (Fraction(2), Fraction(4)),
            "m4n": (Fraction(4), Fraction(8)),
        }
        assert loader.store.metadata["unselected_alternatives"] == ["rdg1", "rdg2"]

    def test_the_rdg_when_chosen(self, mei: dict[str, Path]) -> None:
        loader, timeline = self._read(mei["apparatus"], appXPathQuery=["./rdg"])
        assert [
            (m.id, m.name, m.qstamp, m.actual_length) for m in timeline.measure_map
        ] == [
            ("m1", "1", Fraction(0), Fraction(2)),
            ("m2r", "2", Fraction(2), Fraction(2)),
            ("m3r", "3", Fraction(4), Fraction(2)),
            ("m4", "4", Fraction(6), Fraction(4)),
        ]
        assert timeline.length.value == Fraction(10)
        assert self._spans(timeline) == {
            "b1": (Fraction(0), Fraction(1)),
            "b2": (Fraction(1), Fraction(2)),
            "m2rn": (Fraction(2), Fraction(3)),
            "m2ro": (Fraction(3), Fraction(4)),
            "m3rn": (Fraction(4), Fraction(6)),
            "m4n": (Fraction(6), Fraction(10)),
        }
        assert loader.store.metadata["unselected_alternatives"] == ["lem1", "lem2"]

    def test_the_first_child_of_a_choice_by_default(self, mei: dict[str, Path]) -> None:
        loader, timeline = self._read(mei["choice"])
        assert [
            (m.id, m.name, m.qstamp, m.actual_length) for m in timeline.measure_map
        ] == self._CHOICE_MEASURES
        assert timeline.length.value == Fraction(4)
        assert self._spans(timeline) == {
            "s1": (Fraction(0), Fraction(2)),
            "m2n": (Fraction(2), Fraction(4)),
        }
        # rdg3 holds only a <dir>: not listed, and no row (the loader reads no <dir>).
        assert loader.store.metadata["unselected_alternatives"] == ["corr1"]

    def test_the_child_of_a_choice_chosen(self, mei: dict[str, Path]) -> None:
        loader, timeline = self._read(mei["choice"], choiceXPathQuery=["./corr"])
        assert [
            (m.id, m.name, m.qstamp, m.actual_length) for m in timeline.measure_map
        ] == self._CHOICE_MEASURES
        assert timeline.length.value == Fraction(4)
        assert self._spans(timeline) == {
            "c1": (Fraction(0), Fraction(1)),
            "c2": (Fraction(1), Fraction(2)),
            "m2n": (Fraction(2), Fraction(4)),
        }
        assert loader.store.metadata["unselected_alternatives"] == ["sic1"]

    def test_none_without_alternatives(self, loader: VerovioLoader) -> None:
        assert loader.store.metadata["unselected_alternatives"] == []


class TestIdCheck:
    def test_duplicate_outside_the_join_keys_listed(self, mei: dict[str, Path]) -> None:
        loader = VerovioLoader.from_file(mei["duplicate_dynam"])
        assert loader.store.metadata["duplicate_ids"] == ["dd"]

    def test_duplicate_join_key_refused(self, mei: dict[str, Path]) -> None:
        with pytest.raises(ValueError, match=r"\['m1n'\]"):
            VerovioLoader.from_file(mei["duplicate_note"])


_NAVIGATION = ("markers", "jump_bwd", "jump_fwd", "play_until")


def _navigation(loader: VerovioLoader) -> dict[int, tuple]:
    """Return the navigation columns of the measures that have one."""
    return {
        row["mc"]: tuple(row[column] for column in _NAVIGATION)
        for row in loader.store.measures
        if any(row[column] for column in _NAVIGATION)
    }


class TestRepeatFacts:
    @pytest.fixture(scope="class")
    def flow_only(self) -> VerovioLoader:
        return VerovioLoader.from_file(
            FLOW_CONTROL_DIR / "out_of_the_flow_experience-flow_only.mei",
            options={"expandNever": True},
        )

    def test_flow_only_measure_rows_match_table(self, flow_only: VerovioLoader) -> None:
        tsv = (
            FLOW_CONTROL_DIR
            / "flow_only"
            / "out_of_the_flow_experience-flow_only-canonical.measures.tsv"
        )
        with tsv.open(newline="") as handle:
            table = list(csv.DictReader(handle, delimiter="\t"))
        rows = list(flow_only.store.measures)
        assert len(rows) == len(table) == 15
        facts = [
            (r["mc"], r["start_repeat"], r["end_repeat"], r["volta"]) for r in rows
        ]
        expected = [
            (
                mc,
                t["repeats"] in ("start", "startend"),
                t["repeats"] in ("end", "startend"),
                int(t["volta"]) if t["volta"] else None,
            )
            for mc, t in enumerate(table, start=1)
        ]
        assert facts == expected
        assert [mc for mc, start, _, _ in facts if start] == [4, 9, 10]
        assert [mc for mc, _, end, _ in facts if end] == [3, 5, 8, 10, 11, 14]

    def test_flow_only_navigation(self, flow_only: VerovioLoader) -> None:
        assert _navigation(flow_only) == {
            7: ("fine", None, None, None),
            9: ("segno & coda", None, None, None),
            12: (None, "segno", "coda2", "coda"),
            13: ("coda2", None, None, None),
            15: (None, "start", None, "fine"),
        }

    def test_jumps_play_until_the_fine(self) -> None:
        loader = VerovioLoader.from_file(
            SCORE_DIR / "couperin_concerts" / "c05n05_musete.mei",
            options={"expandNever": True},
        )
        assert _navigation(loader) == {
            6: ("segno", None, None, None),
            16: ("fine", None, None, None),
            17: ("segno2", None, None, None),
            31: (None, "start", None, "fine"),
            32: ("segno3", None, None, None),
            58: (None, "segno", None, "fine"),
        }


def _principal_onsets(rows: list[dict]) -> Counter:
    """Return Verovio's non-grace notes with each principal at its notated onset.

    A non-grace note starting where a grace note of its staff and voice ends
    is a principal; after an accented group its notated onset is the onset of
    the group's first grace note, after an unaccented one its own onset.
    """
    graces = {(r["staff"], r["voice"], _q(r["end"])): r for r in rows if r["grace"]}
    keys: Counter = Counter()
    for row in rows:
        if row["grace"]:
            continue
        onset = _q(row["start"])
        lead = graces.get((row["staff"], row["voice"], onset))
        if lead is not None and lead["grace"] == "acc":
            while lead is not None:
                onset = _q(lead["start"])
                lead = graces.get((row["staff"], row["voice"], onset))
        keys[(onset, row["midi"])] += 1
    return keys


def test_music21_parity() -> None:
    path = VIENNA_DIR / "Chopin_op10_no3.musicxml"
    rows = [
        row
        for row in VerovioLoader.from_file(path)
        .create_timeline()
        .get_events(include_children=True)
        if row["event_type"] == "ScoreNote"
    ]
    reference = [
        row
        for row in Music21Loader.from_file(path)
        .create_timeline()
        .get_events(include_children=True)
        if row["event_type"] == "ScoreNote"
    ]
    assert sum(1 for row in rows if row["grace"]) == 4
    assert sum(1 for row in reference if row["end"] is None) == 4
    expected = Counter(
        (_q(row["start"]), row["midi"]) for row in reference if row["end"] is not None
    )
    assert _principal_onsets(rows) == expected


def _expansion_xfail(reason: str) -> pytest.MarkDecorator:
    return pytest.mark.xfail(raises=AssertionError, strict=True, reason=reason)


HARDENING = [
    pytest.param(
        "couperin_concerts/c05n05_musete.mei",
        id="c05n05_musete",
        marks=_expansion_xfail(
            "Verovio's expansion does not follow the D.C. at MC 31 and the D.S. at "
            "MC 58 that the measure table states"
        ),
    ),
    pytest.param(
        "couperin_concerts/c11n08_Rondeau.mei",
        id="c11n08_Rondeau",
        marks=_expansion_xfail(
            "Verovio's expansion does not follow the D.C.s at MCs 18 and 27 that "
            "the measure table states"
        ),
    ),
    pytest.param(
        "beethoven_woo71/WoO71.mei",
        id="WoO71",
        marks=_expansion_xfail(
            "Verovio's expansion leaves out the endings at MCs 260-261 and the "
            "repeat of their passage"
        ),
    ),
    pytest.param(
        "beethoven_op18-4iv_multimodal/ABC/n04op18-4_04.mei",
        id="n04op18-4_04",
        marks=_expansion_xfail(
            "Verovio's expansion leaves out the endings at MCs 44-45, 93-94, "
            "102-103 and the repeats of their passages"
        ),
    ),
    pytest.param(
        "beethoven_op18-4iv_multimodal/recordings/Beethoven_Op018No4-04.mei",
        id="Beethoven_Op018No4-04",
        marks=_expansion_xfail(
            "the source leaves its first ending at MC 44 open to the end"
        ),
    ),
]


@pytest.mark.slow
@pytest.mark.parametrize("relative", HARDENING)
def test_expansion_matches_flow_control(relative: str) -> None:
    loader = VerovioLoader.from_file(SCORE_DIR / relative)
    timeline = loader.create_timeline()
    printed = {_q(row["start"]): row["mc"] for row in loader.store.measures}
    printed_timeline = VerovioLoader.from_file(
        SCORE_DIR / relative, options={"expandNever": True}
    ).create_timeline()
    stated = loader.create_stated_flow_map(printed_timeline)
    source = None if stated is None else stated.flow_map.resolve(printed_timeline)
    rendered = [
        printed[source.fold(m.qstamp).value if source else m.qstamp]
        for m in timeline.measure_map.measures
    ]
    assert _flow(loader) == rendered


@pytest.mark.slow
@on_pinned_version
@pytest.mark.parametrize(
    "relative,omitted,rendered",
    [
        ("beethoven_woo71/WoO71.mei", [260, 261], 495),
        (
            "beethoven_op18-4iv_multimodal/ABC/n04op18-4_04.mei",
            [44, 45, 93, 94, 102, 103],
            254,
        ),
    ],
    ids=["WoO71", "n04op18-4_04"],
)
def test_omitted_endings_in_provisioned_scores(
    relative: str, omitted: list[int], rendered: int
) -> None:
    loader = VerovioLoader.from_file(SCORE_DIR / relative)
    ids = set(loader.store.metadata["omitted_measures"])
    assert [row["mc"] for row in loader.store.measures if row["id"] in ids] == omitted
    assert len(loader.create_timeline().measure_map.measures) == rendered


class TestGuards:
    def test_missing_dependency(self, monkeypatch: pytest.MonkeyPatch) -> None:
        package = importlib.import_module("timetoalign.loader.score")
        monkeypatch.setitem(sys.modules, "verovio", None)
        monkeypatch.delitem(sys.modules, "timetoalign.loader.score.verovio")
        with pytest.raises(ImportError, match=r"timetoalign\[verovio\]"):
            package.__getattr__("VerovioLoader")

    def test_old_verovio_refused(
        self, monkeypatch: pytest.MonkeyPatch, mei: dict[str, Path]
    ) -> None:
        module = importlib.import_module("timetoalign.loader.score.verovio")

        class OldToolkit:
            def getVersion(self) -> str:
                return "4.3.1-3b8cc17"

        monkeypatch.setattr(module.verovio, "toolkit", OldToolkit)
        with pytest.raises(ImportError, match="found 4.3.1-3b8cc17"):
            VerovioLoader.from_file(mei["basic"])

    def test_qstamp_cross_check(self) -> None:
        module = importlib.import_module("timetoalign.loader.score.verovio")
        module._check_against_qstamps([{"qfrac": [45, 4]}], [{"qstamp": 11.25}])
        with pytest.raises(ValueError, match="does not round to qstamp"):
            module._check_against_qstamps([{"qfrac": [1, 3]}], [{"qstamp": 0.333}])

    def test_nothing_loaded(self) -> None:
        for create in ("create_timeline", "create_physical_timeline"):
            with pytest.raises(ValueError, match="No score loaded"):
                getattr(VerovioLoader(), create)()


_HEADER = (
    '<?xml version="1.0" encoding="UTF-8"?>\n'
    '<mei xmlns="http://www.music-encoding.org/ns/mei" meiversion="5.1">'
    "<meiHead><fileDesc><titleStmt><title>Header only</title></titleStmt><pubStmt/>"
    "</fileDesc></meiHead>{music}</mei>"
)
_SCORE_DEF = (
    '<scoreDef meter.count="4" meter.unit="4"><staffGrp><staffDef n="1" lines="5" '
    'clef.shape="G" clef.line="2"/></staffGrp></scoreDef>'
)
_NO_TIMELINE = (
    "An encoding without measures or staves describes a work but can give no "
    "timeline; load an MEI file that encodes the music itself."
)
_NO_REASON = "Verovio gave no reason (its messages, if any, are on standard error)"


class TestWithoutMusic:
    @pytest.mark.parametrize(
        "music,detail",
        [
            ("", "it has no <music> element"),
            ('<music xml:id="g-3"/>', "its <music> holds no <body>"),
            ("<music><body/></music>", "its <body> holds no <mdiv>"),
            ("<music><body><mdiv/></body></music>", "its <mdiv> holds no <score>"),
            (
                f"<music><body><mdiv><score>{_SCORE_DEF}</score></mdiv></body></music>",
                "its <score> holds no <section>",
            ),
            (
                f"<music><body><mdiv><score>{_SCORE_DEF}<section/></score></mdiv>"
                "</body></music>",
                "its <section> holds no <measure> and no <staff>",
            ),
        ],
        ids=["no-music", "music", "body", "mdiv", "score", "section"],
    )
    def test_header_only(self, tmp_path: Path, music: str, detail: str) -> None:
        path = tmp_path / "header.mei"
        path.write_text(_HEADER.format(music=music), encoding="utf-8")
        with pytest.raises(ValueError) as raised:
            VerovioLoader.from_file(path)
        assert str(raised.value) == (
            f"{path} holds an MEI header and no music: {detail}. {_NO_TIMELINE}"
        )

    def test_without_header(self, tmp_path: Path) -> None:
        path = tmp_path / "bare.mei"
        path.write_text(
            '<mei xmlns="http://www.music-encoding.org/ns/mei"><music/></mei>',
            encoding="utf-8",
        )
        with pytest.raises(ValueError) as raised:
            VerovioLoader.from_file(path)
        assert str(raised.value) == (
            f"{path} holds no music: its <music> holds no <body>. {_NO_TIMELINE}"
        )

    def test_unidentified_xml(self, tmp_path: Path) -> None:
        path = tmp_path / "foo.xml"
        path.write_text('<?xml version="1.0"?><foo/>', encoding="utf-8")
        with pytest.raises(ValueError) as raised:
            VerovioLoader.from_file(path)
        assert str(raised.value) == f"Verovio could not load {path}: {_NO_REASON}"

    @pytest.mark.parametrize(
        "log,reason", [("", _NO_REASON), ("[Error] Stated\n", "[Error] Stated")]
    )
    def test_reason_of_a_stub(self, log: str, reason: str) -> None:
        module = importlib.import_module("timetoalign.loader.score.verovio")

        class Stub:
            def setOptions(self, options: dict) -> None:
                pass

            def loadFile(self, path: str) -> bool:
                return False

            def getLog(self) -> str:
                return log

            def renderToTimemap(self, options: dict) -> list:
                return []

        with pytest.raises(ValueError) as raised:
            module._load_file(Stub(), Path("x.mei"), {})
        assert str(raised.value) == f"Verovio could not load x.mei: {reason}"
        with pytest.raises(ValueError) as raised:
            module._timemap(Stub(), Path("x.mei"))
        assert str(raised.value) == f"Verovio's timemap of x.mei is empty: {reason}"


def _quarter_tones(accidental: str = "1qf") -> str:
    """One measure of four quarter notes stating quarter tones (README "Quarter tones")."""
    notes = "".join(
        f'<note xml:id="{xml_id}" pname="{pname}" oct="4" dur="4" {attribute}/>'
        for xml_id, pname, attribute in (
            ("q1", "e", f'accid="{accidental}"'),
            ("q2", "c", 'accid.ges="su"'),
            ("q3", "b", 'accid="3qf"'),
            ("q4", "f", 'accid="nd"'),
        )
    )
    measure = (
        '<measure xml:id="m1" n="1"><staff xml:id="m1s1" n="1">'
        f'<layer xml:id="m1s1l1" n="1">{notes}</layer></staff></measure>'
    )
    return _HEAD + _score("4/4", measure) + _TAIL


class TestQuarterTones:
    """A quarter tone is the note's cents; an unmapped accidental is refused."""

    def test_the_quarter_tone_is_cents(self, tmp_path: Path) -> None:
        path = tmp_path / "quarter_tones.mei"
        path.write_text(_quarter_tones(), encoding="utf-8")
        table = VerovioLoader.from_file(path).store.notes.table
        assert table.schema.field("cents").type == pa.float64()
        assert [
            (row["name"], row["specific_pitch"], row["cents"])
            for row in table.select(["name", "specific_pitch", "cents"]).to_pylist()
        ] == [
            ("E4", {"fifths": 4, "octave": 4}, -50.0),
            ("C♯4", {"fifths": 7, "octave": 4}, 50.0),
            ("B♭4", {"fifths": -2, "octave": 4}, -50.0),
            ("F4", {"fifths": -1, "octave": 4}, -50.0),
        ]

    @pytest.mark.parametrize("accidental", ["bms", "koron"])
    def test_an_unmapped_accidental_is_refused(
        self, tmp_path: Path, accidental: str
    ) -> None:
        path = tmp_path / "unmapped.mei"
        path.write_text(_quarter_tones(accidental), encoding="utf-8")
        with pytest.raises(ValueError) as caught:
            VerovioLoader.from_file(path)
        message = str(caught.value)
        assert message.startswith(
            f"Note 'q1': unsupported accidental {accidental!r}. Supported: ["
        )
