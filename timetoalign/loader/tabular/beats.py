"""BeatTableLoader, RwcBeatLoader: tables of beats, each a time and a beat label.

A beat table lists the beats of a recording in time order, one row each, with
the beat's time and its label within its measure: the beat files of the RWC
annotations (``t;beat``, ``0.590;2``), the beat tables of the techno corpus
(``time, …, beat_in_measure, …``). The loader reads the rows as ``Beat``
events, like any table, and the same rows as a metric map
(:meth:`BeatTableLoader.create_metric_map`), which the timeline of the beats
holds: the meters the labels show, the first label as the start beat, and the
times as an observed tempo map. The rules are those of
:func:`~timetoalign.timelines.metric_beats.metric_map_from_beats`.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, ClassVar

from timetoalign.loader._source_log import warn_for_source
from timetoalign.loader._sources import (
    Source,
    describe_source,
    iri_reference,
    readable,
)
from timetoalign.loader.base import LoadSourceResult

from .csv import CsvLoader

if TYPE_CHECKING:
    import pandas as pd

    from timetoalign.timelines.base import Timeline
    from timetoalign.timelines.metric import MetricMap

__all__ = ["BeatTableLoader", "RwcBeatLoader"]


class BeatTableLoader(CsvLoader):
    """Loader for a table of beats: per row a time and the beat's label in its measure.

    Configured for the beat tables of the techno corpus (comma-separated,
    the time in ``time``, the label in ``beat_in_measure``); a subclass names
    other columns and delimiters (:class:`RwcBeatLoader`). Every other column
    is kept as a property of the row's ``Beat`` event. Times are read as the
    floats their decimal strings name, never rounded.

    The loader reads one table. :meth:`create_timeline` builds the timeline of
    the beats, which holds the metric map of the same rows, and
    :meth:`create_metric_map` returns that map, which names the timeline. A
    timeline given another ID holds a map of its own, naming that ID.

    Examples:
        >>> from timetoalign.testdata import ensure_data
        >>> path = ensure_data("metric") / "techno_corpus" / "01. See Me Coming.beats.csv"
        >>> loader = BeatTableLoader.from_file(path)
        >>> timeline = loader.create_timeline()
        >>> timeline.n_events
        683
        >>> metric_map = loader.create_metric_map()
        >>> metric_map.readings[0].oscillators[0].meter.to_dict()
        {'use': 'four_beats', 'start_beat': 3}
        >>> timeline.metric_map == metric_map
        True
    """

    _single_source: ClassVar[bool] = True

    start_column = "time"
    end_column = None
    #: The column holding each beat's label within its measure, from 1.
    label_column: ClassVar[str] = "beat_in_measure"
    default_event_type: ClassVar[str] = "Beat"

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._timeline_id: str | None = None
        #: The metric map of every timeline ID, built once each.
        self._metric_maps: dict[str, MetricMap] = {}

    # region Loading

    def _read_dataframe(self, source: Source) -> pd.DataFrame:
        """Read the table, each decimal time as the float nearest to it."""
        import pandas as pd

        with readable(source) as table:
            return pd.read_csv(
                table,
                sep=self.delimiter,
                header=self.header_row,
                encoding=self.encoding,
                float_precision="round_trip",
            )

    def _validate_columns(self, df: pd.DataFrame, source: Source) -> None:
        super()._validate_columns(df, source)
        if self.label_column not in df.columns:
            raise ValueError(
                f"Required column '{self.label_column}' not found in "
                f"{describe_source(source)}. Available columns: {list(df.columns)}"
            )

    def _load_source(self, source: Source) -> LoadSourceResult:
        from timetoalign.timelines.factory import mint_timeline_id

        result = super()._load_source(source)
        # One ID for the beats' timeline and the metric map naming it.
        self._timeline_id = mint_timeline_id(self._unit, self._id_minter)
        return result

    def clear(self) -> None:
        """Clear the loaded table, the ID of its timeline and its metric maps."""
        super().clear()
        self._timeline_id = None
        self._metric_maps = {}

    # endregion

    # region Domain Object Creation

    def create_timeline(
        self,
        uid: str | None = None,
        store_filters: dict[str, dict[str, Any]] | None = None,
        include_stores: list[str] | None = None,
        exclude_stores: list[str] | None = None,
        flatten: bool = False,
    ) -> Timeline:
        """Create the timeline of the beats, one ``Beat`` event per row.

        The timeline holds the metric map of the rows
        (:meth:`create_metric_map`) as
        :attr:`~timetoalign.timelines.base.Timeline.metric_map`. Rows whose
        labels have no reading as a metric map are still the timeline's
        events: the timeline then holds no map, and a warning gives the
        reason :meth:`create_metric_map` raises
        (:class:`~timetoalign.timelines.metric_beats.NoMetricReadingError`;
        any other error propagates).

        Args:
            uid: The timeline's ID; left out, the ID the metric map of
                :meth:`create_metric_map` names. A timeline given another ID
                holds a map of its own naming it, built once for that ID with
                IDs minted for it, so two timelines of the table given two
                IDs share no ID and can stand in one bundle.
            store_filters: As for every event loader.
            include_stores: As for every event loader.
            exclude_stores: As for every event loader.
            flatten: As for every event loader.
        """
        from timetoalign.timelines.metric_beats import NoMetricReadingError

        timeline_id = uid or self._loaded_timeline_id()
        metric_map: MetricMap | None = None
        # The refusal is about the file: its parse's log holds it.
        with self._parse_log(self._sources[-1], after=True):
            try:
                metric_map = self._metric_map_of(timeline_id)
            except NoMetricReadingError as refused:
                warn_for_source(
                    f"the beats of {self._sources[-1].name!r} hold no metric map: "
                    f"{refused}",
                    stacklevel=3,  # the caller of the loader's door
                    logged=f"the beats hold no metric map: {refused}",
                )
        timeline = super().create_timeline(
            uid=timeline_id,
            store_filters=store_filters,
            include_stores=include_stores,
            exclude_stores=exclude_stores,
            flatten=flatten,
        )
        if metric_map is not None:
            timeline.add_metric_map(metric_map)
        return timeline

    def create_metric_map(self) -> MetricMap:
        """Create the metric map of the beats, naming the timeline of :meth:`create_timeline`.

        Meters of an unknown pulse, one per number of beats per measure the
        labels show, one oscillator per run of measures with that number,
        the first label as the start beat where it is not 1, and an observed
        tempo map of every time as written. The map is built once, its IDs
        minted from the loader's minter, so every call and the timeline take
        the same map.

        Raises:
            RuntimeError: If no table is loaded.
            NoMetricReadingError: If the labels break the rules of
                :func:`~timetoalign.timelines.metric_beats.metric_map_from_beats`
                or the times do not increase (naming the row); a
                ``ValueError``.
        """
        return self._metric_map_of(self._loaded_timeline_id())

    # endregion

    def _metric_map_of(self, timeline_id: str) -> MetricMap:
        """The metric map of the rows naming *timeline_id*, built once for it."""
        from timetoalign.timelines.metric_beats import metric_map_from_beats

        held = self._metric_maps.get(timeline_id)
        if held is not None:
            return held
        table = self.table
        if table is None or not self._sources:
            raise RuntimeError("No beat table loaded. Call load() first.")
        start = self.start_column
        assert isinstance(start, str)  # a beat table names its time column
        # Every cell as read; the builder refuses an empty one, naming its row.
        times: list[Any] = table.column(start).to_pylist()
        labels: list[Any] = table.column(self.label_column).to_pylist()
        metric_map = self._metric_maps[timeline_id] = metric_map_from_beats(
            times,
            labels,
            timeline=timeline_id,
            unit=self._unit,
            number_type=self._number_type,
            provenance={
                "method": "imported",
                "basis": [iri_reference(self._sources[-1].name)],
                "note": "the beat labels",
            },
        )
        return metric_map

    def _loaded_timeline_id(self) -> str:
        if self._timeline_id is None:
            raise RuntimeError("No beat table loaded. Call load() first.")
        return self._timeline_id


class RwcBeatLoader(BeatTableLoader):
    """Loader for the beat files of the RWC annotations: ``t;beat`` per line.

    Semicolon-separated, the time in seconds in ``t`` and the beat's label
    in its measure in ``beat`` (``0.590;2``). The files state no note value,
    so the metric map's pulse is ``unknown``.

    Examples:
        >>> from timetoalign.testdata import ensure_data
        >>> path = ensure_data("metric") / "rwc_annotations" / "RWC_C025B.csv"
        >>> metric_map = RwcBeatLoader.from_file(path).create_metric_map()
        >>> len(metric_map.tempo_maps[0].times)
        108
    """

    delimiter: ClassVar[str] = ";"
    start_column = "t"
    label_column: ClassVar[str] = "beat"
