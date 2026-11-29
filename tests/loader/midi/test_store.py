"""Tests for ``MidiEventData``."""

from timetoalign.core import TimeUnit
from timetoalign.loader.midi import MidiEventData

# The columns a MIDI file states for its messages. Pin membership exactly:
# the set is a contract, not a suggestion.
MIDI_EXTRA_COLUMNS = {
    "midi_pitch",
    "velocity",
    "channel",
    "track",
    "control",
    "value",
    "program",
}
# What no MIDI file states, and the name no MIDI pitch column has.
NOT_STATED_COLUMNS = {"voice", "staff", "part_id", "pitch"}


class TestMidiEventData:
    """Tests for the ``MidiEventData`` schema."""

    def test_schema_fields(self) -> None:
        """Schema includes the seven MIDI columns, nothing a MIDI file does not state."""
        schema = MidiEventData.get_schema(TimeUnit.ticks)
        names = set(schema.names)

        # Base columns survive
        assert "id" in names
        assert "start" in names

        assert MIDI_EXTRA_COLUMNS.issubset(names)
        assert NOT_STATED_COLUMNS.isdisjoint(names)

    def test_nullable_fields(self) -> None:
        """Extra fields should be nullable."""
        schema = MidiEventData.get_schema(TimeUnit.ticks)

        assert schema.field("midi_pitch").nullable
        assert schema.field("velocity").nullable
        assert schema.field("control").nullable

    def test_creation_from_dicts(self) -> None:
        """Can create data from dicts with MIDI fields."""
        events = [
            {
                "id": "n1",
                "temporal_type": "interval",
                "event_type": "MidiNote",
                "start": 0,
                "end": 480,
                "midi_pitch": 60,
                "velocity": 100,
                "channel": 1,
            }
        ]
        data = MidiEventData.from_dicts(events, TimeUnit.ticks)

        assert len(data) == 1
        table = data.table
        assert table.column("midi_pitch")[0].as_py() == 60
