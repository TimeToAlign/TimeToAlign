"""Note-on and note-off pairing when a pitch sounds again before its note ends."""

from __future__ import annotations

import warnings
from collections import Counter
from collections.abc import Callable
from pathlib import Path

import mido
import pytest

from timetoalign.loader.midi import MidiLoader, PerformanceMidiLoader, ScoreMidiLoader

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
