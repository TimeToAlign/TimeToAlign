"""Tests for Ieee1599Loader — one IEEE 1599 document → AlignmentBundle.

This module tests ``Ieee1599Loader`` against the six specimens of the
``ieee1599`` corpus.  An IEEE 1599 document encodes one work in several
layers, all of which point back at a single ``<spine>`` through ``event_ref``;
the loader reads that as an alignment whose hub is the spine.

It verifies:

- the spine's **relative** ``timing`` / ``hpos`` deltas accumulating into
  absolute VTU coordinates (see ``tests/loader/alignment/README.md``), with
  source event ids verbatim;
- one LOS timeline carrying notes (one event per notehead), rests and lyric
  syllables at the VTU coordinate of the spine event they reference;
- one integer-pixel graphical SegmentLine per edition, with discrete graphical
  accolade children and raw bounding-box structs, and one seconds physical
  timeline per track (instants at ``start_time``);
- exact timeline uids, whose role component encodes the sanitisation rule;
- the columnar claim topology — one ``MatchClaimField`` for the whole document,
  reached through ``loader.get_field(MatchClaim)``, carrying a unit per row and
  leaving the bundle's per-claim Python list empty;
- the ``from_graph`` cross-section: one row per connected component, spine
  column non-null and unique, asserted cell by cell on the animals specimen;
- fidelity spot-checks — verbatim ``num``/``den`` durations, ``<undefined/>``
  accidentals, ties, tuplets, lyrics, ``<track_general>`` descriptions, and
  media references recorded whether or not the file exists; and
- the loader contract (one document per loader through every ingest method,
  cached timeline building, uid filtering, singleton timeline groups,
  ``get_field`` selector behaviour).

The ``<structural>`` layer has its own module, ``test_ieee1599_structural.py``.

All counts and coordinates are exact per the Zero Tolerance Validation
Policy.  Validation logic is documented in
``tests/loader/alignment/README.md``.
"""

from __future__ import annotations

import re
from collections import Counter
from fractions import Fraction
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

import pyarrow as pa
import pyarrow.compute as pc
import pytest

from tests.alignment.helpers import node_column
from tests.loader.minting import minted, shape, shapes
from timetoalign.alignment.claims import MatchClaim, MatchClaimField
from timetoalign.core import (
    IdCoordinateField,
    Note,
    NumberType,
    Provenance,
    SpecificPitch,
    TimeUnit,
)
from timetoalign.loader.alignment import Ieee1599Loader
from timetoalign.maps.interval import IntervalToConstantMap
from timetoalign.timelines.types import (
    ContinuousPhysicalTimeline,
    DiscreteGraphicalTimeline,
    DiscreteLogicalTimeline,
    SegmentLine,
)

# region Helpers


def _rows(table: pa.Table, **equals: Any) -> list[dict[str, Any]]:
    """Return the rows of *table* whose columns equal the given values."""
    mask = None
    for column, value in equals.items():
        comparison = pc.equal(table.column(column), value)
        mask = comparison if mask is None else pc.and_(mask, comparison)
    if mask is None:
        return table.to_pylist()
    return table.filter(mask).to_pylist()


def _coordinate(event: dict[str, Any], key: str = "start") -> float:
    """Return an event's stored coordinate value."""
    return event[key]["value"]


def _coordinates(timeline: Any, key: str = "start") -> list[float]:
    """Return every event's coordinate on *timeline*, in storage order."""
    return [entry["value"] for entry in timeline.events.table.column(key).to_pylist()]


def _graphical_events(timeline: SegmentLine[DiscreteGraphicalTimeline]) -> pa.Table:
    """Return graphical child events in their parent SegmentLine coordinates."""
    return timeline.get_events().table


def _projection_ids(loader: Ieee1599Loader) -> list[str]:
    """Return the first node's timeline id of every claim, in field order."""
    return node_column(loader.get_field(MatchClaim).table, 0, "timeline_id")


def _layer_uids(loader: Ieee1599Loader) -> dict[str, set[str]]:
    """Map each projection layer onto the timeline uids that belong to it."""
    return {
        "los": {loader.los_uid},
        "notational": set(loader.edition_uids),
        "audio": set(loader.track_uids),
    }


def _claims_per_layer(loader: Ieee1599Loader) -> dict[str, int]:
    """Count the single claim field's rows per projection layer."""
    ids = _projection_ids(loader)
    return {
        layer: sum(1 for timeline_id in ids if timeline_id in uids)
        for layer, uids in _layer_uids(loader).items()
    }


def _first_claim_index(loader: Ieee1599Loader, layer: str) -> int:
    """Return the row index of the first claim projecting from *layer*."""
    uids = _layer_uids(loader)[layer]
    return next(
        index for index, tid in enumerate(_projection_ids(loader)) if tid in uids
    )


# endregion


# region Spine accumulation


class TestSpineAccumulation:
    """The spine's relative deltas accumulate into absolute VTU coordinates."""

    def test_animals_deltas_accumulate(self, ieee1599_loader) -> None:
        """Eight deltas of 0, 1, 1, ... become coordinates 0 ... 7."""
        spine = ieee1599_loader("animals").create_timeline("spine:dlt_.*")

        assert spine.n_events == 8
        assert _coordinates(spine) == [0.0, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0]

    def test_animals_source_ids_are_verbatim(self, ieee1599_loader) -> None:
        """Semantic spine ids survive untouched — ``event_ref`` targets them."""
        spine = ieee1599_loader("animals").create_timeline("spine:dlt_.*")

        assert spine.events.table.column("id").to_pylist() == [
            "event_cow",
            "event_pig",
            "event_dog",
            "event_sheep",
            "event_horse",
            "event_cat",
            "event_rooster",
            "event_duck",
        ]

    def test_animals_locators_are_the_elements_places(self, ieee1599_loader) -> None:
        """Each spine event's steps from the root, then its ``id``."""
        spine = ieee1599_loader("animals").create_timeline("spine:dlt_.*")
        names = ["cow", "pig", "dog", "sheep", "horse", "cat", "rooster", "duck"]

        assert spine.registry.table.column("locator").to_pylist() == [
            [
                {"name": "ieee1599", "value": "1"},
                {"name": "logic", "value": "1"},
                {"name": "spine", "value": "1"},
                {"name": "event", "value": str(k)},
                {"name": "id", "value": f"event_{name}"},
            ]
            for k, name in enumerate(names, start=1)
        ]

    def test_khomus_first_ten_coordinates(self, ieee1599_loader) -> None:
        """Deltas 0,0,0,0,1024,1024,2048,1024,2048,2048 accumulate as expected."""
        spine = ieee1599_loader("khomus").create_timeline("spine:dlt_.*")

        assert _coordinates(spine)[:10] == [
            0.0,
            0.0,
            0.0,
            0.0,
            1024.0,
            2048.0,
            4096.0,
            5120.0,
            7168.0,
            9216.0,
        ]

    def test_gymnopedie_simultaneous_events_share_a_coordinate(
        self, ieee1599_loader
    ) -> None:
        """Nine leading ``timing="0"`` events all sit at coordinate 0."""
        spine = ieee1599_loader("gymnopedie").create_timeline("spine:dlt_.*")

        assert _coordinates(spine)[:10] == [0.0] * 9 + [1024.0]
        assert spine.events.table.column("id").to_pylist()[:7] == [
            "Clef_part_1_1",
            "Clef_part_2_1",
            "KeySignature_part_1_1",
            "KeySignature_part_2_1",
            "TimeSignature_part_1_1",
            "TimeSignature_part_2_1",
            "part_1_voice0_measure1_ev0",
        ]

    @pytest.mark.parametrize(
        "specimen, n_events, n_distinct, length",
        [
            ("gymnopedie", 382, 188, 236544.0),
            ("animals", 8, 8, 7.0),
            ("khomus", 41, 38, 48128.0),
        ],
    )
    def test_spineshape(
        self,
        ieee1599_loader,
        specimen: str,
        n_events: int,
        n_distinct: int,
        length: float,
    ) -> None:
        """Distinct coordinates are fewer than events; length is the delta sum."""
        spine = ieee1599_loader(specimen).create_timeline("spine:dlt_.*")

        assert spine.n_events == n_events
        assert len(set(_coordinates(spine))) == n_distinct
        assert spine.length.value == length

    def test_hpos_is_cumulative_and_deltas_are_not_stored(
        self, ieee1599_loader
    ) -> None:
        """``hpos`` is one cumulative int field; the raw deltas are dropped."""
        spine = ieee1599_loader("khomus").create_timeline("spine:dlt_.*")
        columns = spine.events.table.schema.names

        assert "hpos" in columns
        assert "timing" not in columns
        assert spine.events.table.column("hpos").to_pylist()[:6] == [
            0,
            0,
            0,
            0,
            1024,
            2048,
        ]

    def test_spine_events_stay_interval_free(self, ieee1599_loader) -> None:
        """Spine events are instants: no ``end``, no ``duration``."""
        table = ieee1599_loader("animals").create_timeline("spine:dlt_.*").events.table

        assert table.column("temporal_type").to_pylist() == ["instant"] * 8
        assert table.column("end").null_count == 8
        assert table.column("duration").null_count == 8


# endregion


# region Timeline identity


class TestTimelineIdentity:
    """Timeline types, units and uid roles."""

    def test_gymnopedie_uids(self, ieee1599_loader) -> None:
        """Roles fold accents and collapse runs outside ``[a-z0-9_]``."""
        assert shapes(ieee1599_loader("gymnopedie").timeline_uids) == [
            "spine:dlt",
            "los:dlt",
            "eng_montreal_les_editions_outremontaises_2006:dgt",
            "eng_transcription_2012:dgt",
            "satie_gymnopedie1_coleman:cpt",
            "satie_gymnopedie1_pfaul:cpt",
        ]

    def test_animals_uids(self, ieee1599_loader) -> None:
        """Three editions and two tracks, numbered per timeline type."""
        assert shapes(ieee1599_loader("animals").timeline_uids) == [
            "spine:dlt",
            "los:dlt",
            "farm_picture:dgt",
            "coloring_page:dgt",
            "animal_shapes:dgt",
            "animals_eng:cpt",
            "animals_ita:cpt",
        ]

    def test_timeline_types_and_units(self, ieee1599_loader) -> None:
        """Each layer gets the timeline type its coordinates call for."""
        loader = ieee1599_loader("animals")
        spine = loader.create_timeline("spine:dlt_.*")
        los = loader.create_timeline("los:dlt_.*")
        edition = loader.create_timeline("farm_picture:dgt_.*")
        track = loader.create_timeline("animals_eng:cpt_.*")

        _, page = edition.get_segment_by_index(0)

        assert isinstance(spine, DiscreteLogicalTimeline)
        assert isinstance(los, DiscreteLogicalTimeline)
        assert isinstance(edition, SegmentLine)
        assert type(edition) is SegmentLine[DiscreteGraphicalTimeline]
        assert edition.segment_type is DiscreteGraphicalTimeline
        assert type(page) is SegmentLine[DiscreteGraphicalTimeline]
        assert page.segment_type is DiscreteGraphicalTimeline
        assert isinstance(track, ContinuousPhysicalTimeline)
        assert (spine.unit, spine.number_type) == (TimeUnit.ticks, NumberType.int)
        assert (los.unit, los.number_type) == (TimeUnit.ticks, NumberType.int)
        assert (edition.unit, edition.number_type) == (TimeUnit.pixels, NumberType.int)
        assert (track.unit, track.number_type) == (TimeUnit.seconds, NumberType.float)

    def test_graphical_timeline_rounds_pixels_and_keeps_source_bbox(
        self, ieee1599_loader
    ) -> None:
        """Discrete coordinates round while fractional source values remain."""
        edition = ieee1599_loader("animals").create_timeline("farm_picture:dgt_.*")
        cow = _rows(_graphical_events(edition), event_ref="event_cow")[0]

        assert edition.unit == TimeUnit.pixels
        assert edition.number_type == NumberType.int
        assert _coordinate(cow) == 993.0
        assert cow["source_bbox"] == {
            "ul": {"x": 992.96, "y": 263.32},
            "lr": {"x": 1206.4, "y": 448.92},
        }
        assert "source_upper_left_x" not in _graphical_events(edition).column_names

    def test_graphical_timeline_records_the_declared_measurement_unit(
        self, ieee1599_loader
    ) -> None:
        """The document says ``pixels``; that wording is kept per page."""
        edition = ieee1599_loader("animals").create_timeline("farm_picture:dgt_.*")

        assert [page["measurement_unit"] for page in edition.meta["pages"]] == [
            "pixels"
        ]

    def test_bundle_holds_every_timeline_in_its_own_group(
        self, ieee1599_loader, ieee1599_bundle
    ) -> None:
        """Claims relate singleton groups, each named by its timeline's role."""
        loader = ieee1599_loader("gymnopedie")
        bundle = ieee1599_bundle("gymnopedie")

        assert list(bundle.timelines) == loader.timeline_uids
        group_ids = bundle.group_ids
        assert shapes(group_ids) == ["group"] * len(loader.timeline_uids)
        assert [group.name for group in bundle.groups.values()] == [
            "spine",
            "los",
            "eng_montreal_les_editions_outremontaises_2006",
            "eng_transcription_2012",
            "satie_gymnopedie1_coleman",
            "satie_gymnopedie1_pfaul",
        ]
        assert all(group.n_timelines == 1 for group in bundle.groups.values())
        assert bundle.timeline_to_groups == {
            uid: (group_id,) for uid, group_id in zip(loader.timeline_uids, group_ids)
        }
        assert loader.create_group() is None


# endregion


# region LOS layer


class TestLosLayer:
    """Notes, rests and lyric syllables on the VTU axis."""

    @pytest.mark.parametrize(
        "specimen, n_notes, n_rests, n_syllables",
        [
            ("gymnopedie", 469, 88, 0),
            ("animals", 0, 8, 8),
            ("khomus", 36, 2, 0),
        ],
    )
    def test_event_census(
        self,
        ieee1599_loader,
        specimen: str,
        n_notes: int,
        n_rests: int,
        n_syllables: int,
    ) -> None:
        """One event per notehead, per rest and per lyric syllable."""
        table = ieee1599_loader(specimen).store["los"].table
        census = {
            event_type: table.filter(
                pc.equal(table.column("event_type"), event_type)
            ).num_rows
            for event_type in ("ScoreNote", "Rest", "Syllable")
        }

        assert census == {
            "ScoreNote": n_notes,
            "Rest": n_rests,
            "Syllable": n_syllables,
        }
        assert table.num_rows == n_notes + n_rests + n_syllables

    def test_gymnopedie_first_note(self, ieee1599_loader) -> None:
        """A chord's notehead lands at the VTU of the spine event it names."""
        los = ieee1599_loader("gymnopedie").create_timeline("los:dlt_.*")
        note = _rows(
            los.events.table,
            event_ref="part_1_voice0_measure5_ev1",
            event_type="ScoreNote",
        )

        assert len(note) == 1
        assert _coordinate(note[0]) == 13312.0
        assert note[0]["name"] == "F6 sharp"
        assert note[0]["specific_pitch"] == {"fifths": 6, "octave": 6}
        assert note[0]["octave"] == 6
        assert not {"step", "actual_accidental"} & set(note[0])
        assert note[0]["notehead_index"] == 0
        assert (note[0]["duration_num"], note[0]["duration_den"]) == (1, 4)

    def test_chords_are_recoverable_from_notehead_index(self, ieee1599_loader) -> None:
        """469 noteheads come from 288 chords; grouping recovers them."""
        table = ieee1599_loader("gymnopedie").store["los"].table
        notes = table.filter(pc.equal(table.column("event_type"), "ScoreNote"))
        chords = set(notes.column("event_ref").to_pylist())

        assert notes.num_rows == 469
        assert len(chords) == 288
        # The thickest chord carries four noteheads (indices 0..3).
        assert max(notes.column("notehead_index").to_pylist()) == 3

    def test_duration_is_the_verbatim_num_den_pair(self, ieee1599_loader) -> None:
        """``4/4`` stays ``4/4``; a reduced Fraction would have lost the form."""
        table = ieee1599_loader("animals").store["los"].table
        rest = _rows(table, event_ref="event_cow", event_type="Rest")[0]

        assert (rest["duration_num"], rest["duration_den"]) == (4, 4)
        assert Fraction(rest["duration_num"], rest["duration_den"]) == Fraction(1)

    def test_los_events_stay_interval_free(self, ieee1599_loader) -> None:
        """A notated duration is not a tick length: LOS events are instants."""
        table = ieee1599_loader("khomus").create_timeline("los:dlt_.*").events.table

        assert set(table.column("temporal_type").to_pylist()) == {"instant"}
        assert table.column("end").null_count == table.num_rows

    def test_animals_lyrics(self, ieee1599_loader) -> None:
        """Syllables sit at the VTU of their ``start_event_ref``."""
        table = ieee1599_loader("animals").store["los"].table
        syllables = _rows(table, event_type="Syllable")

        assert len(syllables) == 8
        assert syllables[0]["event_ref"] == "event_cow"
        assert syllables[0]["instant"] == 0
        assert syllables[0]["text"] == (
            "The black and white cow / La mucca bianca e nera"
        )
        assert syllables[-1]["instant"] == 7

    def test_columns_are_pruned_to_what_the_specimen_states(
        self, ieee1599_loader
    ) -> None:
        """No all-null columns: gymnopédie has no lyrics and no tuplets."""
        columns = set(ieee1599_loader("gymnopedie").store["los"].table.schema.names)

        assert {"name", "specific_pitch", "octave", "duration_num"} <= columns
        assert not {"step", "actual_accidental", "cents"} & columns
        assert "text" not in columns
        assert "hyphen" not in columns
        assert "tuplet_enter_num" not in columns

    def test_staff_attributes_are_kept_out_of_the_timeline(
        self, ieee1599_loader
    ) -> None:
        """Clefs / key / time signatures are curated data, not LOS events."""
        loader = ieee1599_loader("gymnopedie")
        staff_list = loader.store["staff_list"].table
        los_refs = set(loader.store["los"].table.column("event_ref").to_pylist())

        assert staff_list.num_rows == 6
        assert staff_list.column("kind").to_pylist() == [
            "time_signature",
            "key_signature",
            "clef",
            "time_signature",
            "key_signature",
            "clef",
        ]
        assert _rows(staff_list, kind="clef")[0]["shape"] == "G"
        assert _rows(staff_list, kind="time_signature")[0]["num"] == 3
        assert "Clef_part_1_1" not in los_refs


# endregion


# region Spelled pitch

#: The first three notes of each specimen's LOS table as ``(name, fifths,
#: octave)``, worked out by hand from the first ``<pitch>`` elements of the
#: file (F -1, C 0, G 1, D 2, A 3, E 4, B 5 on the line of fifths, a sharp +7).
FIRST_NOTES = {
    "gymnopedie": [("F6 sharp", 6, 6), ("A6 natural", 3, 6), ("G6 natural", 1, 6)],
    "khomus": [("B5 natural", 5, 5)] * 3,
    "pazzariello": [("E4 natural", 4, 4)] * 3,
    "serie": [("F5 sharp", 6, 5), ("E5 natural", 4, 5), ("A5 natural", 3, 5)],
    "bach": [("A5 natural", 3, 5), ("D6 natural", 2, 6), ("C6 natural", 0, 6)],
}

#: The ``actual_accidental`` values each specimen states, counted in its text.
ACCIDENTALS = {
    "gymnopedie": {"natural": 369, "sharp": 100},
    "khomus": {"natural": 36},
    "pazzariello": {"natural": 452, "sharp": 357, "double_sharp": 1},
    "serie": {"natural": 1337, "sharp": 1143},
    "bach": {"natural": 871, "sharp": 83, "flat": 84},
}


def _notes(loader: Ieee1599Loader) -> pa.Table:
    """The ``ScoreNote`` rows of a loader's LOS table, in document order."""
    table = loader.store["los"].table
    return table.filter(pc.equal(table.column("event_type"), "ScoreNote"))


def _chords_document(*noteheads: str) -> str:
    """An IEEE 1599 document of one chord per notehead, each on its own spine event.

    Each item is the inner XML of one ``<notehead>`` (a ``<pitch>`` element,
    or ``""`` for a notehead without one).
    """
    spine = "".join(
        f'<event id="e{i}" timing="{min(i, 1)}" hpos="0"/>'
        for i in range(len(noteheads))
    )
    chords = "".join(
        f'<chord event_ref="e{i}"><duration num="1" den="4"/>'
        f"<notehead>{inner}</notehead></chord>"
        for i, inner in enumerate(noteheads)
    )
    return (
        f'<ieee1599><logic><spine>{spine}</spine><los><part id="p">'
        '<voice_list><voice_item id="v" staff_ref="s"/></voice_list>'
        f'<measure number="1"><voice voice_item_ref="v">{chords}</voice></measure>'
        "</part></los></logic><notational/><audio/></ieee1599>"
    )


#: The path of the first ``<pitch>`` of :func:`_chords_document`.
FIRST_PITCH = (
    "/ieee1599[1]/logic[1]/los[1]/part[1]/measure[1]/voice[1]/chord[1]"
    "/notehead[1]/pitch[1]"
)


class TestSpelledPitch:
    """A notehead's pitch as its spelled pitch, name and cents (see README)."""

    @pytest.mark.parametrize("specimen", sorted(FIRST_NOTES))
    def test_first_notes(self, ieee1599_loader, specimen: str) -> None:
        notes = _notes(ieee1599_loader(specimen)).slice(0, 3).to_pylist()

        assert [
            (
                note["name"],
                note["specific_pitch"]["fifths"],
                note["specific_pitch"]["octave"],
            )
            for note in notes
        ] == FIRST_NOTES[specimen]
        assert [note["octave"] for note in notes] == [
            octave for _, _, octave in FIRST_NOTES[specimen]
        ]

    @pytest.mark.parametrize("specimen", sorted(ACCIDENTALS))
    def test_every_accidental_is_counted(
        self, ieee1599_loader, ieee1599_path, specimen: str
    ) -> None:
        notes = _notes(ieee1599_loader(specimen))
        text = ieee1599_path(specimen).read_text(encoding="utf-8-sig")
        in_the_file = Counter(re.findall(r'actual_accidental="([^"]*)"', text))
        named = Counter(
            name.split(" ", 1)[1] for name in notes.column("name").to_pylist()
        )

        assert named == in_the_file == Counter(ACCIDENTALS[specimen])
        assert notes.column("name").null_count == 0
        assert notes.column("specific_pitch").null_count == 0

    @pytest.mark.parametrize("specimen", [*sorted(ACCIDENTALS), "animals"])
    def test_no_quarter_tone_and_no_raw_spelling(
        self, ieee1599_loader, specimen: str
    ) -> None:
        names = set(ieee1599_loader(specimen).store["los"].table.column_names)

        assert not {"cents", "step", "actual_accidental"} & names

    def test_the_pitch_reads_back(self, ieee1599_loader) -> None:
        los = ieee1599_loader("gymnopedie").create_timeline("los:dlt_.*")
        notes = los.get_events(event_type="Note")

        assert notes.get_field(SpecificPitch)[0] == SpecificPitch(fifths=6, octave=6)
        assert notes.get_field(Note)[0].pitch == SpecificPitch(fifths=6, octave=6)

    def test_actual_accidental_is_what_the_page_prints(
        self, ieee1599_loader, ieee1599_path
    ) -> None:
        root = ElementTree.parse(ieee1599_path("bach")).getroot()
        key = root.find("./logic/los/staff_list/staff/key_signature/flat_num")
        assert key is not None and key.get("number") == "1"

        def printed(event_ref: str) -> list[str]:
            (chord,) = root.findall(f"./logic/los//chord[@event_ref='{event_ref}']")
            return [
                accidental.tag
                for accidental in chord.findall("./notehead/printed_accidentals/*")
            ]

        flat, natural = "part_1_voice0_measure11_ev0", "part_1_voice0_measure7_ev2"
        assert printed(flat) == []
        assert printed(natural) == ["natural"]

        notes = _notes(ieee1599_loader("bach"))
        assert [
            (row["name"], row["specific_pitch"])
            for event_ref in (flat, natural)
            for row in _rows(notes, event_ref=event_ref)
        ] == [
            ("B5 flat", {"fifths": -2, "octave": 5}),
            ("B5 natural", {"fifths": 5, "octave": 5}),
        ]

    def test_an_octave_that_is_no_integer_is_valid(self) -> None:
        loader = Ieee1599Loader().load_string(
            _chords_document(
                '<pitch step="C" octave="4" actual_accidental="natural"/>',
                '<pitch step="B" octave="?" actual_accidental="flat"/>',
                '<pitch step="D" octave="4" actual_accidental="sharp"/>',
            )
        )

        assert [
            (row["name"], row["specific_pitch"], row["octave"])
            for row in _notes(loader).to_pylist()
        ] == [
            ("C4 natural", {"fifths": 0, "octave": 4}, 4),
            ("B? flat", None, None),
            ("D4 sharp", {"fifths": 9, "octave": 4}, 4),
        ]

    def test_every_value_the_dtd_allows(self) -> None:
        loader = Ieee1599Loader().load_string(
            _chords_document(
                '<pitch step="C" octave="4" actual_accidental="demisharp"/>',
                '<pitch step="B" octave="3" actual_accidental="flat_and_a_half"/>',
                '<pitch step="E" octave="4" actual_accidental="sharp_and_a_half"/>',
                '<pitch step="D" octave="5" actual_accidental="demiflat"/>',
                '<pitch step="G" octave="2" actual_accidental="double_flat"/>',
                '<pitch step="A" octave="4" actual_accidental="none"/>',
                '<pitch step="F" octave="4"/>',
                '<pitch step="none" octave="4" actual_accidental="natural"/>',
                "",
            )
        )
        rows = _notes(loader).to_pylist()

        def pitch(fifths: int, octave: int) -> dict[str, int]:
            return {"fifths": fifths, "octave": octave}

        assert [
            (row["name"], row["specific_pitch"], row["cents"], row["octave"])
            for row in rows
        ] == [
            ("C4 demisharp", pitch(0, 4), 50.0, 4),
            ("B3 flat_and_a_half", pitch(-2, 3), -50.0, 3),
            ("E4 sharp_and_a_half", pitch(11, 4), 50.0, 4),
            ("D5 demiflat", pitch(2, 5), -50.0, 5),
            ("G2 double_flat", pitch(-13, 2), None, 2),
            ("A4 none", pitch(3, 4), None, 4),
            ("F4", None, None, 4),
            (None, None, None, 4),
            (None, None, None, None),
        ]
        los = loader.create_timeline("los:dlt_.*")
        assert los.get_events(event_type="Note").get_field(Note)[0].cents == 50.0

    @pytest.mark.parametrize(
        ("pitch", "message"),
        [
            (
                '<pitch step="C" octave="4" actual_accidental="triple_sharp"/>',
                f"The <pitch> element {FIRST_PITCH} states actual_accidental "
                "'triple_sharp', which IEEE 1599 does not define (none, natural, "
                "sharp, flat, double_sharp, double_flat, demisharp, demiflat, "
                "sharp_and_a_half, flat_and_a_half).",
            ),
            (
                '<pitch step="H" octave="4" actual_accidental="natural"/>',
                f"The <pitch> element {FIRST_PITCH} states step 'H', which IEEE "
                "1599 does not define (A to G, or none).",
            ),
        ],
    )
    def test_a_value_the_dtd_does_not_define_is_refused(
        self, pitch: str, message: str
    ) -> None:
        with pytest.raises(ValueError) as raised:
            Ieee1599Loader().load_string(_chords_document(pitch))

        assert str(raised.value) == message


# endregion


# region Notational and audio layers


class TestNotationalLayer:
    """One graphical SegmentLine per edition; boxes as interval events."""

    @pytest.mark.parametrize(
        "specimen, uid, n_events, length",
        [
            (
                "gymnopedie",
                "eng_montreal_les_editions_outremontaises_2006:dgt_.*",
                382,
                7686.0,
            ),
            ("gymnopedie", "eng_transcription_2012:dgt_.*", 382, 7356.0),
            ("animals", "farm_picture:dgt_.*", 8, 2807.0),
            ("animals", "coloring_page:dgt_.*", 6, 968.0),
            ("animals", "animal_shapes:dgt_.*", 13, 991.0),
            ("khomus", "original_score:dgt_.*", 39, 7418.0),
            ("khomus", "finale_transcription:dgt_.*", 39, 16926.0),
        ],
    )
    def test_editionshape(
        self,
        ieee1599_loader,
        specimen: str,
        uid: str,
        n_events: int,
        length: float,
    ) -> None:
        """Every graphical event remains on its edition's SegmentLine."""
        edition = ieee1599_loader(specimen).create_timeline(uid)

        assert _graphical_events(edition).num_rows == n_events
        assert edition.length.value == length

    def test_box_becomes_an_interval_event(self, ieee1599_loader) -> None:
        """The raw integer box is one nested struct, not flat box columns."""
        edition = ieee1599_loader("animals").create_timeline("farm_picture:dgt_.*")
        events = _graphical_events(edition)
        cow = _rows(events, event_ref="event_cow")[0]

        assert cow["temporal_type"] == "interval"
        assert _coordinate(cow, "start") == 993.0
        assert _coordinate(cow, "end") == 1206.0
        assert cow["bbox"] == {"ul": {"x": 993, "y": 263}, "lr": {"x": 1206, "y": 449}}
        assert "upper_left_y" not in events.column_names
        assert "lower_right_y" not in events.column_names
        assert cow["file_name"] == "score_files/farm_picture/animal_colors.jpg"

    def test_integral_boxes_omit_the_source_bbox(self, ieee1599_loader) -> None:
        """Verbatim boxes are stored only when rounding would lose precision."""
        edition = ieee1599_loader("gymnopedie").create_timeline(
            "eng_montreal_les_editions_outremontaises_2006:dgt_.*"
        )

        assert "source_bbox" not in _graphical_events(edition).column_names

    def test_pages_are_identified_on_every_box(self, ieee1599_loader) -> None:
        """Four pages per gymnopédie edition, recoverable per box."""
        loader = ieee1599_loader("gymnopedie")
        edition = loader.create_timeline(
            "eng_montreal_les_editions_outremontaises_2006:dgt_.*"
        )
        pages = edition.meta["pages"]

        assert [page["position_in_group"] for page in pages] == [1, 2, 3, 4]
        assert pages[0]["file_name"] == (
            "score/Montreal/IMSLP01599-Satie_Gymnopedies-1.png"
        )
        assert set(
            _graphical_events(edition).column("position_in_group").to_pylist()
        ) == {
            1,
            2,
            3,
            4,
        }

    def test_gymnopedie_accolades_are_pinned_to_their_pages(
        self, ieee1599_loader
    ) -> None:
        """The half-span rule finds 4, 5, 5, 4 systems on every edition."""
        loader = ieee1599_loader("gymnopedie")
        counts = []
        for uid in loader.edition_uids:
            edition = loader.create_timeline(uid)
            counts.append(
                (
                    edition.n_segments,
                    [page.n_segments for _, _, page in edition.iter_segments()],
                )
            )

        assert counts == [(4, [4, 5, 5, 4]), (4, [4, 5, 5, 4])]

    def test_page_children_name_their_own_image(self, ieee1599_loader) -> None:
        """Each page child is one ``<graphic_instance>``: one file, one origin."""
        edition = ieee1599_loader("gymnopedie").create_timeline(
            "eng_montreal_les_editions_outremontaises_2006:dgt_.*"
        )
        pages = [page for _, _, page in edition.iter_segments()]

        # A page is named by its position; its id is minted by the loader.
        assert [page.name for page in pages] == [
            f"page_{index}" for index in (1, 2, 3, 4)
        ]
        assert [shape(page.id) for page in pages] == ["dgt"] * 4
        assert [page.meta["page"]["position_in_group"] for page in pages] == [
            1,
            2,
            3,
            4,
        ]
        assert [page.meta["page"]["file_name"] for page in pages] == [
            f"score/Montreal/IMSLP01599-Satie_Gymnopedies-{index}.png"
            for index in (1, 2, 3, 4)
        ]
        assert [page.length.value for page in pages] == [1694, 2152, 2105, 1735]
        accolades = [accolade for _, _, accolade in pages[0].iter_segments()]
        assert [accolade.name for accolade in accolades] == [
            f"accolade_{index}" for index in (1, 2, 3, 4)
        ]
        assert [shape(accolade.id) for accolade in accolades] == ["dgt"] * 4
        ids = [page.id for page in pages] + [accolade.id for accolade in accolades]
        assert len(set(ids)) == len(ids)

    def test_gymnopedie_first_drop_starts_the_second_accolade(
        self, ieee1599_loader
    ) -> None:
        """The first page's first >half-span reset ends the first accolade."""
        edition = ieee1599_loader("gymnopedie").create_timeline(
            "eng_montreal_les_editions_outremontaises_2006:dgt_.*"
        )
        _, page = edition.get_segment_by_index(0)
        _, first = page.get_segment_by_index(0)
        _, second = page.get_segment_by_index(1)
        first_rows = first.events.table.to_pylist()
        second_rows = second.events.table.to_pylist()

        assert first.length.value == 426
        assert len(first_rows) == 22
        assert first_rows[-1]["start"]["value"] == 411.0
        # The drop from 411 to 53 (358 pixels) passes half the span of
        # 49..422 (186.5 pixels), so 53 opens the second accolade.
        assert second_rows[0]["start"]["value"] == 53.0

    def test_page_file_map_resolves_each_gymnopedie_page(self, ieee1599_loader) -> None:
        """Every page's first box maps to its verbatim image file name."""
        edition = ieee1599_loader("gymnopedie").create_timeline(
            "eng_montreal_les_editions_outremontaises_2006:dgt_.*"
        )
        page_starts = [
            offset.value + page.get_events().table.to_pylist()[0]["start"]["value"]
            for _, offset, page in edition.iter_segments()
        ]
        cmap = edition.get_conversion_map("file_name")

        assert isinstance(cmap, IntervalToConstantMap)
        assert cmap.end == edition.length.value
        assert cmap.to_dict()["type"] == "PiecewiseMap"
        assert [(start, cmap(start)) for start in page_starts] == [
            (50.0, "score/Montreal/IMSLP01599-Satie_Gymnopedies-1.png"),
            (1749.0, "score/Montreal/IMSLP01599-Satie_Gymnopedies-2.png"),
            (3943.0, "score/Montreal/IMSLP01599-Satie_Gymnopedies-3.png"),
            (6007.0, "score/Montreal/IMSLP01599-Satie_Gymnopedies-4.png"),
        ]

    @pytest.mark.parametrize(
        "specimen, page_accolade_counts",
        [
            ("gymnopedie", [(4, 18), (4, 18)]),
            ("animals", [(1, 3), (1, 1), (1, 1)]),
            ("khomus", [(1, 4), (1, 4)]),
            ("pazzariello", [(3, 34), (2, 14)]),
            ("serie", [(28, 463)]),
            ("bach", [(3, 48), (3, 48), (2, 24)]),
        ],
    )
    def test_every_specimen_loads_its_paged_editions(
        self,
        ieee1599_loader,
        specimen: str,
        page_accolade_counts: list[tuple[int, int]],
    ) -> None:
        """All six specimens load with their observed pages and accolades."""
        loader = ieee1599_loader(specimen)
        bundle = loader.create_bundle()
        editions = [loader.create_timeline(uid) for uid in loader.edition_uids]

        assert [
            (
                edition.n_segments,
                sum(page.n_segments for _, _, page in edition.iter_segments()),
            )
            for edition in editions
        ] == page_accolade_counts
        assert len(bundle.groups) == len(loader.timeline_uids)


class TestAudioLayer:
    """One seconds timeline per track; track events as instants."""

    @pytest.mark.parametrize(
        "specimen, uid, n_events, length",
        [
            ("gymnopedie", "satie_gymnopedie1_coleman:cpt_.*", 382, 188.77),
            ("gymnopedie", "satie_gymnopedie1_pfaul:cpt_.*", 382, 192.22),
            ("animals", "animals_eng:cpt_.*", 8, 39.0),
            ("animals", "animals_ita:cpt_.*", 8, 37.5),
            ("khomus", "khomus_audio:cpt_.*", 41, 46.98),
            ("khomus", "khomus_video:cpt_.*", 41, 45.88),
        ],
    )
    def test_trackshape(
        self,
        ieee1599_loader,
        specimen: str,
        uid: str,
        n_events: int,
        length: float,
    ) -> None:
        """Track indexing is complete per track, and lengths are exact."""
        track = ieee1599_loader(specimen).create_timeline(uid)

        assert track.n_events == n_events
        assert track.length.value == length

    def test_track_event_is_an_instant(self, ieee1599_loader) -> None:
        """Start times are seconds; the file name travels with the event."""
        track = ieee1599_loader("animals").create_timeline("animals_eng:cpt_.*")
        pig = _rows(track.events.table, event_ref="event_pig")[0]

        assert pig["temporal_type"] == "instant"
        assert _coordinate(pig) == 6.5
        assert pig["file_name"] == "audio_files/animals_eng.mp3"

    def test_track_general_is_recorded(self, ieee1599_loader) -> None:
        """``<track_general>`` reaches the timeline whole and verbatim."""
        track = ieee1599_loader("gymnopedie").create_timeline(
            "satie_gymnopedie1_coleman:cpt_.*"
        )

        assert track.meta["performers"] == [{"name": "Chase Coleman", "type": "piano"}]
        assert track.meta["notes"] == "Chase Coleman"
        # The specimen states no ``<recordings>`` for this track, so no key.
        assert "recordings" not in track.meta

    def test_track_without_a_general_section(self, ieee1599_loader) -> None:
        """Nothing is invented for a track that describes itself no further."""
        track = ieee1599_loader("khomus").create_timeline("khomus_audio:cpt_.*")

        assert track.meta["performers"] == [
            {"name": "Audio performance", "type": "khomus"}
        ]
        assert "notes" not in track.meta
        assert "recordings" not in track.meta

    def test_declared_format_may_contradict_the_extension(
        self, ieee1599_loader, ieee1599_dir
    ) -> None:
        """``video_avi`` naming a ``.mp4`` is recorded verbatim, not corrected."""
        track = ieee1599_loader("khomus").create_timeline("khomus_video:cpt_.*")

        assert track.meta["file_name"] == "audio_files/khomus_video.mp4"
        assert track.meta["file_format"] == "video_avi"
        assert (ieee1599_dir / "Khorus Music" / track.meta["file_name"]).exists()


# endregion


# region Claims


class TestClaims:
    """The columnar spine-hub claim topology."""

    @pytest.mark.parametrize(
        "specimen, los, notational, audio",
        [
            ("gymnopedie", 557, 764, 764),
            ("animals", 16, 27, 16),
            ("khomus", 38, 78, 82),
        ],
    )
    def test_claim_counts(
        self,
        ieee1599_loader,
        ieee1599_bundle,
        specimen: str,
        los: int,
        notational: int,
        audio: int,
    ) -> None:
        """One claim per projected event: LOS + graphic + track."""
        loader = ieee1599_loader(specimen)
        bundle = ieee1599_bundle(specimen)

        assert len(loader.get_field(MatchClaim)) == los + notational + audio
        assert len(loader) == los + notational + audio
        assert len(bundle.match_claim_table) == los + notational + audio
        assert _claims_per_layer(loader) == {
            "los": los,
            "notational": notational,
            "audio": audio,
        }

    def test_get_field_returns_the_one_field(self, ieee1599_loader) -> None:
        """The uniform field API: both selectors resolve to one field."""
        loader = ieee1599_loader("animals")
        field = loader.get_field(MatchClaim)

        assert isinstance(field, MatchClaimField)
        assert len(field) == 59
        assert loader.get_field(MatchClaimField) is field
        assert loader.claim_field is field

    def test_get_field_rejects_other_selectors(self, ieee1599_loader) -> None:
        """Non-claim selectors are refused."""
        loader = ieee1599_loader("animals")

        with pytest.raises(TypeError, match="MatchClaim"):
            loader.get_field(str)

    @pytest.mark.parametrize(
        "layer, unit",
        [
            ("los", TimeUnit.ticks),
            ("notational", TimeUnit.pixels),
            ("audio", TimeUnit.seconds),
        ],
    )
    def test_claim_units_are_per_row(
        self, ieee1599_loader, layer: str, unit: TimeUnit
    ) -> None:
        """One field, but each row carries its own layer's unit on its first node."""
        loader = ieee1599_loader("animals")
        claim = loader.get_field(MatchClaim)[_first_claim_index(loader, layer)]

        assert claim.nodes[0].start.unit == unit
        assert claim.nodes[1].start.unit == TimeUnit.ticks
        assert claim.nodes[1].timeline_id == loader.spine_uid
        assert claim.is_synchronous

    def test_first_graphic_claim_is_exact(self, ieee1599_loader) -> None:
        """The first gymnopédie box: edition x=50 against spine VTU 0."""
        loader = ieee1599_loader("gymnopedie")
        claim = loader.get_field(MatchClaim)[_first_claim_index(loader, "notational")]

        assert claim.nodes[0].timeline_id == loader.edition_uids[0]
        assert shape(claim.nodes[0].timeline_id) == (
            "eng_montreal_les_editions_outremontaises_2006:dgt"
        )
        assert claim.nodes[0].start.value == 50.0
        assert claim.nodes[1].start.value == 0

    def test_claim_provenance(self, ieee1599_loader) -> None:
        """The document's ``creator`` is named; the alignment is read, not run."""
        field = ieee1599_loader("gymnopedie").get_field(MatchClaim)

        assert field.provenance == Provenance(
            method="imported", note="Finale Plugin ieee1599_event_ref"
        )
        assert {claim.certainty for claim in field} == {1.0}

    @pytest.mark.parametrize("specimen", ["animals", "khomus"])
    def test_claims_name_their_events(self, ieee1599_loader, specimen: str) -> None:
        """Each claim names a layer event and the spine event it references.

        The first node is an event of the layer's timeline (a graphic event
        lives on an accolade of its edition), at the coordinate that timeline
        gives the event; the second is the spine event the layer event's
        ``event_ref`` names, at its VTU.
        """
        loader = ieee1599_loader(specimen)
        spine = loader.create_timeline(loader.spine_uid)
        layers = {uid: loader.create_timeline(uid) for uid in loader.timeline_uids}
        event_refs = {
            (uid, row["id"]): row["event_ref"]
            for uid, timeline in layers.items()
            if uid != loader.spine_uid
            for row in timeline.get_events(include_children=True).table.to_pylist()
        }
        claims = list(loader.get_field(MatchClaim))
        assert len(claims) == len(event_refs)
        assert {(c.nodes[0].timeline_id, c.nodes[0].event_id) for c in claims} == set(
            event_refs
        )
        for claim in claims:
            timeline = layers[claim.nodes[0].timeline_id]
            assert (
                claim.nodes[1].event_id
                == event_refs[(claim.nodes[0].timeline_id, claim.nodes[0].event_id)]
            )
            assert (claim.nodes[0].start, claim.nodes[1].start) == (
                timeline.get_coordinate_for(
                    claim.nodes[0].event_id, format="coordinate"
                ),
                spine.get_coordinate_for(claim.nodes[1].event_id, format="coordinate"),
            )

    def test_layer_events_are_given_ids(self, ieee1599_path) -> None:
        """Layer events are minted from the loader's minter, one batch per type.

        The spine's and the LOS's timeline ids are minted first, then the
        eight rests and the eight syllables of the LOS, in document order.
        """
        loader = Ieee1599Loader.from_file(ieee1599_path("animals"), seed=0)
        los = loader.create_timeline(loader.los_uid)
        ids = minted(0, "dlt", "dlt", *["rest"] * 8, *["syllable"] * 8)
        assert los.events.table.column("id").to_pylist() == ids[2:]


# endregion


# region Cross-section


class TestCrossSection:
    """``get_matchstamp_table(from_graph=True)`` — the aligned instants."""

    @pytest.mark.parametrize(
        "specimen, n_rows, n_spine_coordinates",
        [
            ("gymnopedie", 188, 188),
            ("animals", 8, 8),
            ("khomus", 38, 38),
        ],
    )
    def test_row_count(
        self,
        ieee1599_loader,
        ieee1599_bundle,
        specimen: str,
        n_rows: int,
        n_spine_coordinates: int,
    ) -> None:
        """One row per component, never more than one per spine coordinate."""
        table = ieee1599_bundle(specimen).get_matchstamp_table(from_graph=True)
        spine_column = IdCoordinateField.from_table(
            table, ieee1599_loader(specimen).spine_uid
        )

        assert table.num_rows == n_rows
        assert all(spine_column[position] is not None for position in range(n_rows))
        assert (
            len({spine_column[position].value for position in range(n_rows)}) == n_rows
        )
        assert n_rows <= n_spine_coordinates
        spine = ieee1599_loader(specimen).create_timeline("spine:dlt_.*")
        assert len(set(_coordinates(spine))) == n_spine_coordinates

    def test_every_timeline_participates(
        self, ieee1599_loader, ieee1599_bundle
    ) -> None:
        """The cross-section spans all six gymnopédie timelines."""
        loader = ieee1599_loader("gymnopedie")
        table = ieee1599_bundle("gymnopedie").get_matchstamp_table(from_graph=True)

        assert sorted(table.column_names) == sorted(loader.timeline_uids)

    def test_gymnopedie_origin_row(self, ieee1599_bundle) -> None:
        """The work's origin, as every layer states it."""
        table = ieee1599_bundle("gymnopedie").get_matchstamp_table(from_graph=True)
        rows = [
            {
                name: (
                    None
                    if (
                        coordinate := IdCoordinateField.from_table(table, name)[
                            position
                        ]
                    )
                    is None
                    else coordinate.value
                )
                for name in table.column_names
            }
            for position in range(table.num_rows)
        ]
        rows = [{shape(name): value for name, value in row.items()} for row in rows]
        origin = [row for row in rows if row["spine:dlt"] == 0.0]

        assert origin == [
            {
                "spine:dlt": 0.0,
                "los:dlt": 0.0,
                "eng_montreal_les_editions_outremontaises_2006:dgt": 49.0,
                "eng_transcription_2012:dgt": 75.0,
                "satie_gymnopedie1_coleman:cpt": 2.46,
                "satie_gymnopedie1_pfaul:cpt": 0.5,
            }
        ]

    def test_animals_cross_section_cell_by_cell(self, ieee1599_bundle) -> None:
        """The one specimen with no merging: eight animals, every cell exact."""
        table = ieee1599_bundle("animals").get_matchstamp_table(from_graph=True)
        rows = [
            {
                name: (
                    None
                    if (
                        coordinate := IdCoordinateField.from_table(table, name)[
                            position
                        ]
                    )
                    is None
                    else coordinate.value
                )
                for name in table.column_names
            }
            for position in range(table.num_rows)
        ]
        rows = [{shape(name): value for name, value in row.items()} for row in rows]
        by_spine = {row["spine:dlt"]: row for row in rows}

        assert sorted(by_spine) == [0.0, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0]
        # The cow: depicted twice in "Animal shapes", the collapse keeps the
        # smaller rounded box coordinate (14 rather than 159).
        assert by_spine[0.0] == {
            "spine:dlt": 0.0,
            "los:dlt": 0.0,
            "farm_picture:dgt": 993.0,
            "coloring_page:dgt": 234.0,
            "animal_shapes:dgt": 14.0,
            "animals_eng:cpt": 0.0,
            "animals_ita:cpt": 0.0,
        }
        # The dog: absent from "Animal shapes"? No — absent from the colouring
        # page, which does not depict it.
        assert by_spine[2.0]["coloring_page:dgt"] is None
        assert by_spine[2.0]["animal_shapes:dgt"] == 704.0
        # The cat: absent from the colouring page too.
        assert by_spine[5.0]["coloring_page:dgt"] is None
        # The pig and the sheep are missing from "Animal shapes".
        assert by_spine[1.0]["animal_shapes:dgt"] is None
        assert by_spine[3.0]["animal_shapes:dgt"] is None
        # The duck, last event: both recordings and all three pictures.
        assert by_spine[7.0] == {
            "spine:dlt": 7.0,
            "los:dlt": 7.0,
            "farm_picture:dgt": 2656.0,
            "coloring_page:dgt": 387.0,
            "animal_shapes:dgt": 22.0,
            "animals_eng:cpt": 39.0,
            "animals_ita:cpt": 37.5,
        }


# endregion


# region Loader contract


class TestLoaderContract:
    """Two-phase lifecycle, caching and error paths."""

    def test_curated_store_tables(self, ieee1599_loader) -> None:
        """Curated layer tables, not the generic tag auto-flatten."""
        loader = ieee1599_loader("gymnopedie")

        assert loader.keys() == [
            "spine",
            "los",
            "staff_list",
            "notational",
            "audio",
            "structural",
        ]
        assert loader.store["notational"].table.num_rows == 764
        assert loader.store["audio"].table.num_rows == 764

    def test_file_metadata(self, ieee1599_loader) -> None:
        """Root attributes plus ``<general>`` bibliography."""
        metadata = ieee1599_loader("gymnopedie").file_metadata

        assert metadata["version"] == "1.0"
        assert metadata["creator"] == "Finale Plugin"
        assert metadata["title"] == "Gymnopédie No. 1"
        assert metadata["work_title"] == "3 Gymnopédies"
        assert metadata["authors"] == [{"name": "Erik Satie", "type": "composer"}]

    def test_bom_and_doctype_are_handled(self, ieee1599_loader, ieee1599_path) -> None:
        """Three specimens carry a UTF-8 BOM and all declare a DOCTYPE."""
        raw = ieee1599_path("animals").read_bytes()

        assert raw.startswith(b"\xef\xbb\xbf")
        assert b"<!DOCTYPE ieee1599" in raw
        assert ieee1599_loader("animals").file_metadata["version"] == "1.0"

    def test_create_timeline_caches(self, ieee1599_loader) -> None:
        """A timeline is built once and handed out again."""
        loader = ieee1599_loader("animals")

        assert loader.create_timeline("los:dlt_.*") is loader.create_timeline(
            "los:dlt_.*"
        )
        assert loader.create_timeline() is loader.create_timeline("spine:dlt_.*")

    def test_create_timeline_rejects_unknown_uid(self, ieee1599_loader) -> None:
        """An unknown uid names the available ones."""
        with pytest.raises(KeyError, match="spine:dlt_"):
            ieee1599_loader("animals").create_timeline("nope:cpt_.*")

    def test_create_timelines_id_pattern(self, ieee1599_loader) -> None:
        """Timelines are filterable by a uid regex, matching and not."""
        loader = ieee1599_loader("animals")

        assert shapes(tl.id for tl in loader.create_timelines(":cpt")) == [
            "animals_eng:cpt",
            "animals_ita:cpt",
        ]
        assert loader.create_timelines("no-such-timeline") == []

    def test_one_document_per_loader(self, ieee1599_path) -> None:
        """One spine, one bundle: a second document needs a second loader."""
        loader = Ieee1599Loader.from_file(ieee1599_path("animals"))

        with pytest.raises(ValueError) as raised:
            loader.load(ieee1599_path("khomus"))
        assert str(raised.value) == (
            f"Ieee1599Loader reads one source and already holds "
            f"{ieee1599_path('animals')}; use a new loader for "
            f"{ieee1599_path('khomus')}, or call clear() first."
        )
        with pytest.raises(ValueError, match=r"Ieee1599Loader reads one source; got 2"):
            Ieee1599Loader().load(ieee1599_path("animals"), ieee1599_path("khomus"))
        empty = Ieee1599Loader()
        with pytest.raises(ValueError) as raised:
            empty.load()
        assert str(raised.value) == "Ieee1599Loader reads one source; got none."
        assert empty.sources == []
        assert empty.timeline_uids == []

    def test_string_and_element_ingest_share_the_guard(self, ieee1599_path) -> None:
        """Every door into the parse is one document wide, not just ``load()``."""
        xml = ieee1599_path("khomus").read_text(encoding="utf-8-sig")
        loader = Ieee1599Loader.from_file(ieee1599_path("animals"))

        with pytest.raises(ValueError, match="already holds"):
            loader.load_string(xml)
        with pytest.raises(ValueError, match="already holds"):
            loader.load_element(ElementTree.fromstring(xml))
        assert shapes(loader.timeline_uids) == [
            "spine:dlt",
            "los:dlt",
            "farm_picture:dgt",
            "coloring_page:dgt",
            "animal_shapes:dgt",
            "animals_eng:cpt",
            "animals_ita:cpt",
        ]

    def test_layers_of_one_label_get_distinct_roles(self) -> None:
        """Layers sharing a label take roles from more of what the source states."""
        loader = Ieee1599Loader().load_string(
            "<ieee1599><logic><spine /></logic><notational>"
            '<graphic_instance_group description="Score">'
            '<graphic_instance file_name="p1.png" /></graphic_instance_group>'
            '<graphic_instance_group description="Score">'
            '<graphic_instance file_name="q1.png" /></graphic_instance_group>'
            "</notational><audio>"
            '<track file_name="a/take.mp3" /><track file_name="b/take.mp3" />'
            '<track file_name="spine.wav" /></audio></ieee1599>'
        )

        roles = [
            "score_p1_png",
            "score_q1_png",
            "a_take_mp3",
            "b_take_mp3",
            "spine_wav",
        ]
        assert shapes(loader.timeline_uids) == [
            "spine:dlt",
            "los:dlt",
            *(f"{role}:dgt" for role in roles[:2]),
            *(f"{role}:cpt" for role in roles[2:]),
        ]
        for role in roles:
            assert shape(loader.create_timeline(f"{role}:.*").id).startswith(f"{role}:")

    def test_string_ingest_accepts_a_first_document(self, ieee1599_path) -> None:
        """The guard refuses a second document, not the first one."""
        xml = ieee1599_path("animals").read_text(encoding="utf-8-sig")
        loader = Ieee1599Loader().load_string(xml)

        assert shape(loader.spine_uid) == "spine:dlt"
        assert len(loader) == 59

    def test_empty_curated_layers_have_stable_tables(self) -> None:
        """The four primary layers exist even when their XML content is empty."""
        loader = Ieee1599Loader().load_string(
            "<ieee1599><logic><spine /></logic><notational /><audio /></ieee1599>"
        )

        assert loader.keys() == ["spine", "los", "notational", "audio"]
        assert {name: table.table.num_rows for name, table in loader.store.items()} == {
            "spine": 0,
            "los": 0,
            "notational": 0,
            "audio": 0,
        }
        assert loader.store["spine"].table.schema.names == [
            "id",
            "event_type",
            "instant",
            "hpos",
        ]
        assert loader.store["los"].table.schema.names == [
            "id",
            "event_type",
            "instant",
            "event_ref",
            "part",
            "staff",
            "voice",
            "measure",
            "notehead_index",
            "duration_num",
            "duration_den",
            "tuplet_enter_num",
            "tuplet_enter_den",
            "tuplet_in_num",
            "tuplet_in_den",
            "augmentation_dots",
            "name",
            "specific_pitch",
            "octave",
            "cents",
            "printed_accidental",
            "tie",
            "text",
            "hyphen",
        ]
        assert loader.store["notational"].table.schema.names == [
            "timeline_uid",
            "edition",
            "id",
            "event_type",
            "start",
            "end",
            "event_ref",
            "bbox",
            "source_bbox",
            "file_name",
            "position_in_group",
        ]
        assert loader.store["audio"].table.schema.names == [
            "timeline_uid",
            "track",
            "id",
            "event_type",
            "instant",
            "event_ref",
            "file_name",
        ]

    def test_methods_before_load(self) -> None:
        """The two-phase contract is enforced, not assumed."""
        loader = Ieee1599Loader()

        with pytest.raises(RuntimeError, match="load"):
            loader.get_field(MatchClaim)
        with pytest.raises(RuntimeError, match="load"):
            loader.create_timeline()
        with pytest.raises(RuntimeError, match="load"):
            loader.create_bundle()

    def test_clear_resets_everything(self, ieee1599_path) -> None:
        """``clear()`` returns the loader to its unloaded state."""
        loader = Ieee1599Loader.from_file(ieee1599_path("animals"))
        loader.clear()

        assert shapes(loader.timeline_uids) == []
        assert loader.claim_field is None
        assert len(loader) == 0
        assert repr(loader) == "Ieee1599Loader(not loaded)"

    def test_repr(self, ieee1599_loader) -> None:
        """The repr states the layer shape."""
        assert repr(ieee1599_loader("animals")) == (
            "Ieee1599Loader(spine=8, los=16, editions=3, tracks=2, claims=59)"
        )


# endregion


# region Large specimens


@pytest.mark.slow
class TestLargeSpecimens:
    """The three specimens whose full parse is too slow for the fast lane."""

    def test_pazzarielloshape(self, ieee1599_loader, ieee1599_bundle) -> None:
        """616 spine events, two editions, one recording, 129 syllables."""
        loader = ieee1599_loader("pazzariello")
        bundle = ieee1599_bundle("pazzariello")

        assert loader.create_timeline("spine:dlt_.*").n_events == 616
        assert shapes(loader.timeline_uids) == [
            "spine:dlt",
            "los:dlt",
            "musescore_transcription:dgt",
            "partitura_autografa:dgt",
            "recording_01:cpt",
        ]
        assert _claims_per_layer(loader) == {
            "los": 1070,
            "notational": 1162,
            "audio": 616,
        }
        assert len(bundle.match_claim_table) == 2848
        assert bundle.get_matchstamp_table(from_graph=True).num_rows == 294

    def test_pazzariello_undefined_accidentals(self, ieee1599_loader) -> None:
        """``<undefined/>`` is recorded as such — never dropped, never inferred."""
        table = ieee1599_loader("pazzariello").store["los"].table
        undefined = _rows(table, printed_accidental="undefined")

        assert len(undefined) == 2
        assert [row["event_ref"] for row in undefined] == [
            "baritono1_meas19_voice1_ev3",
            "baritono1_meas19_voice1_ev4",
        ]
        assert [row["name"] for row in undefined] == [
            "F4 double_sharp",
            "A4 natural",
        ]
        assert [row["specific_pitch"] for row in undefined] == [
            {"fifths": 13, "octave": 4},
            {"fifths": 3, "octave": 4},
        ]
        assert undefined[0]["instant"] == 34080

    def test_pazzariello_tuplets_and_lyrics(self, ieee1599_loader) -> None:
        """All four tuplet integers and the syllable hyphenation survive."""
        table = ieee1599_loader("pazzariello").store["los"].table
        tuplets = table.filter(pc.is_valid(table.column("tuplet_enter_num")))
        syllables = _rows(table, event_type="Syllable")

        assert tuplets.num_rows == 51
        assert tuplets.to_pylist()[0]["tuplet_enter_num"] == 3
        assert tuplets.to_pylist()[0]["tuplet_enter_den"] == 16
        assert tuplets.to_pylist()[0]["tuplet_in_num"] == 1
        assert tuplets.to_pylist()[0]["tuplet_in_den"] == 8
        assert len(syllables) == 129
        assert syllables[0]["text"] == "Mo',"
        assert syllables[0]["hyphen"] == "no"
        assert syllables[1]["hyphen"] == "yes"

    def test_serieshape(self, ieee1599_loader, ieee1599_bundle) -> None:
        """One edition of 28 pages, six tracks of unequal completeness."""
        loader = ieee1599_loader("serie")
        bundle = ieee1599_bundle("serie")

        assert loader.create_timeline("spine:dlt_.*").n_events == 3509
        assert shapes(loader.edition_uids) == ["serie_in_9_8:dgt"]
        assert len(loader.create_timeline("serie_in_9_8:dgt_.*").meta["pages"]) == 28
        assert [loader.create_timeline(uid).n_events for uid in loader.track_uids] == [
            3509,
            3509,
            3509,
            3509,
            3507,
            852,
        ]
        assert _claims_per_layer(loader) == {
            "los": 3443,
            "notational": 3442,
            "audio": 18395,
        }
        assert len(bundle.match_claim_table) == 25280
        assert bundle.get_matchstamp_table(from_graph=True).num_rows == 1154

    def test_serie_track_recordings(self, ieee1599_loader) -> None:
        """The only specimen with ``<recordings>`` keeps their attributes."""
        track = ieee1599_loader("serie").create_timeline("serie_9_8_sito:cpt_.*")

        assert track.meta["recordings"] == [{"date": "1988", "studio_name": "LIM"}]
        assert track.meta["notes"] == (
            "Computer music master produced at LIM by Antonio José Rodriguez "
            "Selles and Goffredo Haus (1988)"
        )

    def test_bachshape(self, ieee1599_loader, ieee1599_bundle) -> None:
        """Three editions, four recordings, 140 ties."""
        loader = ieee1599_loader("bach")
        bundle = ieee1599_bundle("bach")
        los = loader.store["los"].table

        assert loader.create_timeline("spine:dlt_.*").n_events == 1144
        assert shapes(loader.edition_uids) == [
            "transcription:dgt",
            "breitkopf_und_hartel_1878:dgt",
            "leipzig_ca_1750:dgt",
        ]
        assert los.filter(pc.equal(los.column("tie"), True)).num_rows == 140
        assert _claims_per_layer(loader) == {
            "los": 1132,
            "notational": 3397,
            "audio": 4576,
        }
        assert len(bundle.match_claim_table) == 9105
        assert bundle.get_matchstamp_table(from_graph=True).num_rows == 571

    def test_bach_media_references_are_dangling(
        self, ieee1599_loader, ieee1599_path
    ) -> None:
        """Every referenced file is absent from disk, yet recorded verbatim."""
        loader = ieee1599_loader("bach")
        directory = ieee1599_path("bach").parent
        names = [
            loader.create_timeline(uid).meta["file_name"] for uid in loader.track_uids
        ]

        assert names == [
            "audio_files/bach_artefuga_01_orchestra.mp3",
            "audio_files/zoltan_kocsis_keyboard.mp3",
            "audio_files/emerson_string_quartet.mp3",
            "audio_files/christoph_lahme_harmonium.mp3",
        ]
        assert not any((directory / Path(name)).exists() for name in names)


# endregion


def test_source_recorded_in_metadata(ieee1599_path) -> None:
    """A filesystem source is recorded as its path in ``metadata["sources"]``."""
    path = ieee1599_path("bach")
    loader = Ieee1599Loader.from_file(path)
    (entry,) = loader.metadata["sources"]
    assert sorted(entry) == ["loaded_at", "path"]
    assert entry["path"] == str(path)
    assert loader.metadata["source_count"] == 1
