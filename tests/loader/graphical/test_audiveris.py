"""Tests for AudiverisLayoutLoader.

The specimen is the Audiveris book of Chaminade's Sérénade op. 29
(``ensure_data("audiveris")``). The validation logic is documented in
``tests/loader/graphical/README.md`` ("``AudiverisLayoutLoader``"). All
expected values are exact and read from the sheet files by hand.
"""

from __future__ import annotations

import logging

import pytest

from tests.helpers import steps
from tests.loader.graphical.page_trees import (
    assert_image_space_invariant,
    child_offsets,
    own_boxes,
)
from timetoalign.core import Quadrilateral
from timetoalign.loader.graphical import AudiverisLayoutLoader, HorizontalLinePath
from timetoalign.loader.score import AudiverisLoader
from timetoalign.testdata import ensure_data
from timetoalign.timelines import DiscreteGraphicalTimeline, SegmentLine

BOOK = ensure_data("audiveris") / "IMSLP226462.omr"
LOGGER = "timetoalign.loader.graphical.audiveris"


def _quadrilateral(*corners: tuple[int, int]) -> Quadrilateral:
    return Quadrilateral.from_points(list(corners), unit="pixels")


@pytest.fixture(scope="module")
def loader() -> AudiverisLayoutLoader:
    return AudiverisLayoutLoader.from_file(BOOK)


@pytest.fixture(scope="module")
def volume(loader: AudiverisLayoutLoader) -> SegmentLine:
    return loader.create_timeline(uid="book", box_ids="m{n}")


class TestTree:
    def test_volume(self, volume: SegmentLine) -> None:
        assert volume.length.value == 54530
        assert volume.is_locked
        pages = [volume.get_child(page) for page in volume.list_children()]
        assert [page.name for page in pages] == ["3", "4", "5", "6", "7"]
        assert [page.length.value for page in pages] == [
            8929,
            11405,
            11401,
            11391,
            11404,
        ]
        assert child_offsets(volume) == [0, 8929, 20334, 31735, 43126]

    def test_sheet_3(self, volume: SegmentLine) -> None:
        page = volume.get_child(volume.list_children()[0])
        assert isinstance(page, SegmentLine) and page.is_locked
        assert page.meta == {"image": "sheet#3/BINARY.png"}
        accolades = [page.get_child(child) for child in page.list_children()]
        assert all(isinstance(a, DiscreteGraphicalTimeline) for a in accolades)
        assert [a.name for a in accolades] == ["1", "2", "3", "4"]
        assert [a.length.value for a in accolades] == [2067, 2289, 2284, 2289]
        assert child_offsets(page) == [0, 2067, 4356, 6640]
        assert accolades[0].meta == {
            "box": _quadrilateral(
                (801, 799), (2868, 791), (2868, 1147), (801, 1155)
            ).to_dict(),
            "image": "sheet#3/BINARY.png",
        }

    def test_pages_as_roots(self, loader: AudiverisLayoutLoader) -> None:
        pages = loader.create_timelines()
        assert [(page.name, page.length.value) for page in pages] == [
            ("3", 8929),
            ("4", 11405),
            ("5", 11401),
            ("6", 11391),
            ("7", 11404),
        ]

    def test_paths(self, loader: AudiverisLayoutLoader) -> None:
        paths = loader.create_paths()
        assert list(paths) == [3, 4, 5, 6, 7]
        assert paths[3].pieces[0] == HorizontalLinePath(
            x0=801, x1=2868, y=973, tolerance=182
        )
        assert paths[3].offsets == (0, 2067, 4356, 6640)

    def test_unrecognised_sheets_warned(self, caplog: pytest.LogCaptureFixture) -> None:
        with caplog.at_level(logging.WARNING, logger=LOGGER):
            AudiverisLayoutLoader.from_file(BOOK)
        assert [
            record.getMessage() for record in caplog.records if record.name == LOGGER
        ] == [
            f"{BOOK}: 3 sheet(s) were not recognised by Audiveris and have no layout: "
            "sheet(s) 1, 2, 8."
        ]


class TestBoxes:
    def test_stack_5_of_sheet_3(self, volume: SegmentLine) -> None:
        page = volume.get_child(volume.list_children()[0])
        accolade = page.get_child(page.list_children()[0])
        box = next(box for box in own_boxes(accolade) if box.id == "m5")
        assert box.shape == _quadrilateral(
            (2502, 792), (2868, 791), (2868, 1147), (2502, 1149)
        )
        assert (box.start.value, box.duration.value) == (1701, 366)

    def test_counts_and_invariant(self, volume: SegmentLine) -> None:
        per_sheet = []
        for page_id in volume.list_children():
            page = volume.get_child(page_id)
            per_sheet.append(
                sum(
                    len(own_boxes(page.get_child(child)))
                    for child in page.list_children()
                )
            )
        assert per_sheet == [20, 20, 22, 22, 27]
        assert_image_space_invariant(volume)

    def test_locators_are_the_measures(self, volume: SegmentLine) -> None:
        rows = volume.registry.filter(kinds="Box").table
        located = dict(
            zip(
                rows.column("id").to_pylist(),
                rows.column("locator").to_pylist(),
                strict=True,
            )
        )
        measures = AudiverisLoader.from_file(BOOK).store.measures.table
        assert [located[f"m{n}"] for n in range(1, 112)] == measures.column(
            "locator"
        ).to_pylist()
        assert located["m5"] == steps("sheet=3, system=1, stack=5")
