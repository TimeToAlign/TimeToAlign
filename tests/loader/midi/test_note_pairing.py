"""Note-on and note-off pairing when a pitch sounds again before its note ends."""

from __future__ import annotations

import warnings
from collections import Counter
from collections.abc import Callable
from pathlib import Path

import mido
import pytest

from timetoalign.loader.midi import MidiLoader, PerformanceMidiLoader, ScoreMidiLoader
from timetoalign.loader.score import Music21Loader, PartituraLoader
from timetoalign.loader.score.base import ScoreLoader

# The loaders that pair the file's messages themselves.
LOADERS: dict[str, Callable[[], MidiLoader]] = {
    "performance": PerformanceMidiLoader,
    "score-mido": lambda: ScoreMidiLoader(parser="mido"),
}


def _write(path: Path, messages: list[tuple[int, mido.Message]], end: int) -> Path:
    """Write one track of *messages*, each at its absolute tick, closed at *end*."""
    mid = mido.MidiFile(type=0, ticks_per_beat=480)
    track = mido.MidiTrack()
    mid.tracks.append(track)
    tick = 0
    for at, message in sorted(messages, key=lambda pair: pair[0]):
        track.append(message.copy(time=at - tick))
        tick = at
    track.append(mido.MetaMessage("end_of_track", time=end - tick))
    mid.save(path)
    return path


def _on(note: int, velocity: int, channel: int = 0) -> mido.Message:
    """A note-on message."""
    return mido.Message("note_on", note=note, velocity=velocity, channel=channel)


def _off(note: int, channel: int = 0) -> mido.Message:
    """A note-off message."""
    return mido.Message("note_off", note=note, velocity=0, channel=channel)


def _notes(loader: MidiLoader) -> Counter:
    """The loader's notes as ``(start, pitch, duration, velocity, channel, track)``.

    Ticks are stored as ``{numerator, denominator}`` structs, each an integer.
    """
    rows = [
        row
        for row in loader.events.table.to_pylist()
        if row["event_type"] == "MidiNote"
    ]
    for row in rows:
        assert row["start"]["denominator"] == 1
        assert row["duration"]["denominator"] == 1
    return Counter(
        (
            row["start"]["numerator"],
            row["midi_pitch"],
            row["duration"]["numerator"],
            row["velocity"],
            row["channel"],
            row["track"],
        )
        for row in rows
    )


@pytest.fixture
def overlapping_path(tmp_path: Path) -> Path:
    """The file of the README's four overlapping cases, one track, 480 PPQ."""
    return _write(
        tmp_path / "overlapping.mid",
        [
            # Two C4 overlapping.
            (0, _on(60, 100)),
            (240, _on(60, 90)),
            (480, _off(60)),
            (720, _off(60)),
            # Three D4 deep, a stray D4 note-off and an E4 on channel 1.
            (1000, _on(62, 10)),
            (1000, _on(64, 50, channel=1)),
            (1050, _off(62, channel=1)),
            (1100, _on(62, 20)),
            (1200, _on(62, 30)),
            (1300, _off(62)),
            (1400, _off(62)),
            (1500, _off(62)),
            (1600, _off(64, channel=1)),
            # F4 ended once by a velocity-0 note-on.
            (2000, _on(65, 80)),
            (2100, _on(65, 70)),
            (2240, _on(65, 0)),
            (2400, _off(65)),
        ],
        end=2400,
    )


@pytest.mark.parametrize("name", LOADERS)
def test_overlapping_notes_close_first_on_first_off(
    name: str, overlapping_path: Path
) -> None:
    """Every note-on starts a note; each end closes the earliest open note."""
    stated = sum(
        1
        for track in mido.MidiFile(overlapping_path).tracks
        for message in track
        if message.type == "note_on" and message.velocity > 0
    )
    loader = LOADERS[name]()
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        loader.load(overlapping_path)

    assert stated == 8
    assert len(loader.events) == 8
    assert _notes(loader) == Counter(
        [
            (0, 60, 480, 100, 0, 0),
            (240, 60, 480, 90, 0, 0),
            (1000, 62, 300, 10, 0, 0),
            (1100, 62, 300, 20, 0, 0),
            (1200, 62, 300, 30, 0, 0),
            (1000, 64, 600, 50, 1, 0),
            (2000, 65, 240, 80, 0, 0),
            (2100, 65, 300, 70, 0, 0),
        ]
    )


@pytest.mark.parametrize("name", LOADERS)
def test_unended_note_ends_with_its_track(name: str, tmp_path: Path) -> None:
    """A note no message ends ends at its track's end, with one warning."""
    path = _write(tmp_path / "unended.mid", [(0, _on(67, 64))], end=960)
    loader = LOADERS[name]()
    with pytest.warns(UserWarning) as caught:
        loader.load(path)

    assert [str(w.message) for w in caught] == [
        "1 note on track 0 of unended.mid is not ended by a note-off; "
        "it ends with the track, at tick 960."
    ]
    assert _notes(loader) == Counter([(0, 67, 960, 64, 0, 0)])


def _left_out(path: Path | None, left: int, stated: int) -> str:
    """The warning naming the notes Partitura's reading leaves out of *path*.

    Without *path*, the text the parse's log records: it names no path,
    since the parse names its file.
    """
    where = "the file" if path is None else f"'{path}'"
    return (
        f"Partitura leaves out {left} of the {stated} notes {where} states: a "
        "note-on of a pitch still sounding on its track and channel replaces that "
        "note, and a note no message ends is not read. "
        "ScoreMidiLoader(parser='mido') reads every one."
    )


def _user_warnings(load: Callable[[], object]) -> list[str]:
    """The ``UserWarning`` messages *load* emits."""
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        load()
    return [str(w.message) for w in caught if w.category is UserWarning]


def test_partitura_score_path_names_the_notes_it_leaves_out(
    overlapping_path: Path,
) -> None:
    """Partitura keeps one note per key; its notes keep their joined messages."""
    loader = ScoreMidiLoader()

    assert _user_warnings(lambda: loader.load(overlapping_path)) == [
        _left_out(overlapping_path, 4, 8)
    ]
    assert len(loader.events) == 4
    assert _notes(loader) == Counter(
        [
            (240, 60, 240, 90, 0, 0),
            (1200, 62, 100, 30, 0, 0),
            (1000, 64, 600, 50, 1, 0),
            (2100, 65, 140, 70, 0, 0),
        ]
    )


def test_partitura_loader_names_the_notes_it_leaves_out(
    overlapping_path: Path,
) -> None:
    """PartituraLoader joins the file's messages to the notes Partitura reads."""
    loader = PartituraLoader()

    assert _user_warnings(lambda: loader.load(overlapping_path)) == [
        _left_out(overlapping_path, 4, 8)
    ]
    rows = [
        row
        for row in loader.events.table.to_pylist()
        if row["event_type"] == "MidiNote"
    ]
    assert Counter(
        (row["midi_pitch"], row["velocity"], row["channel"], row["track"])
        for row in rows
    ) == Counter([(60, 90, 0, 0), (62, 30, 0, 0), (64, 50, 1, 0), (65, 70, 0, 0)])


def test_partitura_names_an_unended_note(tmp_path: Path) -> None:
    """A note no message ends is not read by Partitura, and the warning says so."""
    # Partitura's pitch spelling fails on a file of no note it reads, so one
    # note here is ended.
    path = _write(
        tmp_path / "unended.mid",
        [(0, _on(67, 64)), (0, _on(69, 60)), (480, _off(69))],
        end=960,
    )
    loader = ScoreMidiLoader()

    assert _user_warnings(lambda: loader.load(path)) == [_left_out(path, 1, 2)]
    assert _notes(loader) == Counter([(0, 69, 480, 60, 0, 0)])


def _decided_path(tmp_path: Path) -> Path:
    """The README's file of one group the rule decides and one it does not."""
    return _write(
        tmp_path / "decided.mid",
        [
            (0, _on(50, 64, channel=3)),
            (452, _on(50, 64, channel=3)),
            (473, _off(50, channel=3)),
            (2165, _off(50, channel=3)),
            (0, _on(62, 64)),
            (10, _on(62, 64)),
            (20, _off(62)),
            (20, _off(62)),
        ],
        end=2165,
    )


@pytest.mark.parametrize("name", LOADERS)
def test_the_pairing_logs_where_it_decided(name: str, tmp_path: Path) -> None:
    """Values in tests/loader/midi/README.md, "The pairing says where it decided"."""
    path = _decided_path(tmp_path)
    loader = LOADERS[name]().load(path)

    (parse,) = loader.parses
    assert parse.log == (
        "INFO: track 0, channel 3, MIDI pitch 50: note-ons at ticks 0, 452 and "
        "note-offs at ticks 473, 2165 are paired first on, first off, as the notes "
        "0–473, 452–2165\n"
        "INFO: 2 notes started while a note of their track, channel "
        "and MIDI pitch was sounding, in 2 groups of overlapping notes; first on, "
        "first off decided where the notes end in 1 of them"
    )
    assert Counter(note[:3] for note in _notes(loader).elements()) == Counter(
        [(0, 50, 473), (452, 50, 1713), (0, 62, 20), (10, 62, 10)]
    )


@pytest.mark.parametrize("name", LOADERS)
def test_a_file_without_overlaps_has_no_log(name: str, tmp_path: Path) -> None:
    """Values in tests/loader/midi/README.md, "The pairing says where it decided"."""
    path = _write(tmp_path / "plain.mid", [(0, _on(60, 64)), (480, _off(60))], 480)

    (parse,) = LOADERS[name]().load(path).parses

    assert parse.log is None


def test_partitura_s_warning_is_its_parse_s_log(overlapping_path: Path) -> None:
    """Values in tests/loader/midi/README.md, "The pairing says where it decided"."""
    loader = ScoreMidiLoader()

    assert _user_warnings(lambda: loader.load(overlapping_path)) == [
        _left_out(overlapping_path, 4, 8)
    ]
    (parse,) = loader.parses
    assert parse.log == f"UserWarning: {_left_out(None, 4, 8)}"
    ignoring = ScoreMidiLoader()
    with warnings.catch_warnings(record=True) as shown:
        warnings.simplefilter("ignore")
        ignoring.load(overlapping_path)
    assert shown == []
    assert [parse.log for parse in ignoring.parses] == [parse.log]


_SUMMARY = (
    "INFO: {stacked} started while a note of its track, channel and MIDI pitch "
    "was sounding, in 1 group of overlapping notes; first on, first off decided "
    "where the notes end in {decided} of them"
)


@pytest.mark.parametrize("name", LOADERS)
def test_a_group_sounding_at_the_track_s_end(name: str, tmp_path: Path) -> None:
    """Values in tests/loader/midi/README.md, "The pairing says where it decided"."""
    path = _write(
        tmp_path / "eot.mid", [(0, _on(60, 64)), (10, _on(60, 64)), (20, _off(60))], 30
    )
    loader = LOADERS[name]()
    unended = (
        "1 note on track 0 of eot.mid is not ended by a note-off; it ends with "
        "the track, at tick 30."
    )

    assert _user_warnings(lambda: loader.load(path)) == [unended]
    (parse,) = loader.parses
    assert parse.log == (
        f"UserWarning: {unended}\n"
        "INFO: track 0, channel 0, MIDI pitch 60: note-ons at ticks 0, 10 and "
        "note-offs at ticks 20 and the track's end at tick 30 are paired first on, "
        "first off, as the notes 0–20, 10–30\n"
        + _SUMMARY.format(stacked="1 note", decided=1)
    )
    assert _notes(loader) == Counter([(0, 60, 20, 64, 0, 0), (10, 60, 20, 64, 0, 0)])


@pytest.mark.parametrize("name", LOADERS)
def test_a_group_the_track_s_end_alone_ends(name: str, tmp_path: Path) -> None:
    """Values in tests/loader/midi/README.md, "The pairing says where it decided"."""
    path = _write(tmp_path / "eot.mid", [(0, _on(60, 64)), (10, _on(60, 64))], 30)
    loader = LOADERS[name]()
    unended = (
        "2 notes on track 0 of eot.mid are not ended by a note-off; they end with "
        "the track, at tick 30."
    )

    assert _user_warnings(lambda: loader.load(path)) == [unended]
    (parse,) = loader.parses
    assert parse.log == (
        f"UserWarning: {unended}\n" + _SUMMARY.format(stacked="1 note", decided=0)
    )


@pytest.mark.parametrize("reader", [Music21Loader, PartituraLoader])
def test_a_join_of_another_parser_s_notes_logs_no_overlap(
    reader: Callable[[], ScoreLoader], tmp_path: Path
) -> None:
    """Values in tests/loader/midi/README.md, "The pairing says where it decided"."""
    path = _decided_path(tmp_path)

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        (parse,) = reader().load(path).parses

    assert parse.log == (
        None if reader is Music21Loader else f"UserWarning: {_left_out(None, 2, 4)}"
    )
