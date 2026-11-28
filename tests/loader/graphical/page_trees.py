"""Helpers reading the page timelines graphical loaders build: offsets, Boxes, invariant."""

from __future__ import annotations

from timetoalign.core import Box, Shape
from timetoalign.timelines import Timeline


def child_offsets(line: Timeline) -> list[int]:
    """The offsets of *line*'s children, in order."""
    return [line.get_child_offset(uid).value for uid in line.list_children()]


def own_boxes(timeline: Timeline) -> list[Box]:
    """The Box events a timeline holds itself, in table order."""
    table = timeline.get_events(include_children=False).table
    return [
        Box.from_row(row, unit=timeline.unit, number_type=timeline.number_type)
        for row in table.to_pylist()
        if row["event_type"] == "Box"
    ]


def assert_image_space_invariant(timeline: Timeline) -> None:
    """start = x_min - o(T) and duration = x_max - x_min, on T and its subtree."""
    stated = timeline.meta.get("box")
    origin = (
        0
        if stated is None
        else Shape.from_dict(
            stated, unit=timeline.unit, number_type=timeline.number_type
        ).x_min.value
    )
    for box in own_boxes(timeline):
        assert box.start.value == box.shape.x_min.value - origin
        assert box.duration.value == box.shape.x_max.value - box.shape.x_min.value
    for child_id in timeline.list_children():
        assert_image_space_invariant(timeline.get_child(child_id))
