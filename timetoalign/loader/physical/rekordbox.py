"""Load Rekordbox XML collections as structured physical timelines.

A Rekordbox beat grid is a meter, a start beat and a tempo map. Each
``<TEMPO Inizio=… Bpm=… Metro=… Battito=…>`` row of a track anchors one beat
of the grid at ``Inizio`` seconds, labels it beat ``Battito`` of a bar of
``Metro``, and generates beats ``60 / Bpm`` seconds apart until the next row.
The loader states the grid as a metric map
(:class:`~timetoalign.timelines.metric.MetricMap`) on the track's seconds
axis, which the track's timeline holds: one meter per ``Metro`` (a pulse
of one ``1/denominator`` note with the role ``beat``, a measure grouping
``numerator`` beats), one reading, and a ``steady`` tempo map with an entry
``{at: Inizio, bpm: Bpm, per: [1, denominator]}`` per row.

**Where one row ends and the next begins.** Rekordbox rounds an anchor to
three decimals and, when a later row moves its anchor, freezes the beats
before it, so the beat a row would generate just before the next row's anchor
is that anchor, displaced by a few milliseconds. A beat of a row that falls
within half of that row's beat before the next row's ``Inizio`` is that
anchor and is not counted; at exactly half a beat it is kept. The next row's
anchor is therefore the beat after the last beat kept. Its row continues the
running count when its ``Metro`` is the running meter and its ``Battito`` is
the label the count reaches there, and then adds a tempo entry only; a row
that breaks the count starts a new oscillator at that beat, with its own meter
and ``start_beat``. Where the last beat kept and the next anchor are not one
beat of the running tempo apart, that beat lasts until the anchor: a tempo
entry at the beat's address states its rate, so that every beat of the
rendered grid sounds where Rekordbox places it. A row whose every beat lies
within half a beat of the next row states no beat; its tempo entry stays in
the map and the beat before it is timed through it.

The rule is a heuristic: what Rekordbox does for anchor displacements beyond
half a beat has not been studied.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from bisect import bisect_right
from collections.abc import Callable
from dataclasses import dataclass, field
from fractions import Fraction
from itertools import count, groupby
from typing import TYPE_CHECKING, Any
from urllib.parse import quote

from timetoalign.alignment import AlignmentBundle
from timetoalign.core.ids import CMAP_PREFIX, MEASURE_MAP_PREFIX
from timetoalign.core.time import number_to_json
from timetoalign.loader._sources import Source, describe_source, readable
from timetoalign.loader.base import Loader

if TYPE_CHECKING:
    from timetoalign.core import NumberType
    from timetoalign.timelines import MeasureMap
    from timetoalign.timelines.metric import MetricMap


@dataclass(frozen=True)
class RekordboxTempo:
    """One Rekordbox ``TEMPO`` row: the anchor of a stretch of the beat grid."""

    inizio: Fraction
    bpm: Fraction
    metro: str
    battito: int

    @property
    def numerator(self) -> int:
        """Return the meter numerator."""
        return int(self.metro.split("/", maxsplit=1)[0])

    @property
    def denominator(self) -> int:
        """Return the meter denominator."""
        return int(self.metro.split("/", maxsplit=1)[1])

    @property
    def beat_seconds(self) -> Fraction:
        """The length of one beat of the row, in seconds."""
        return Fraction(60) / self.bpm


@dataclass(frozen=True)
class RekordboxTrack:
    """Metadata and grids parsed from one collection track.

    Attributes:
        source_name: The file name of the export the track was read from.
    """

    track_id: str
    name: str
    total_time: Fraction
    average_bpm: float | None
    sample_rate: int | None
    location: str | None
    tempos: tuple[RekordboxTempo, ...]
    position_marks: tuple[dict[str, str], ...]
    source_name: str | None = None


@dataclass(frozen=True)
class _Beat:
    """One beat of a rendered grid, numbered across the reading's oscillators."""

    seconds: Fraction
    measure: int
    beat: int
    #: The beat's note value, in quarters.
    quarters: Fraction
    #: The meter of the beat's oscillator, as ``numerator/denominator``.
    signature: str
    #: The length of a measure of that meter, in quarters.
    nominal: Fraction


@dataclass
class _Running:
    """The oscillator the count runs on, and the row whose beats it sounds."""

    id: str
    meter: str
    numerator: int
    start_beat: int
    row: RekordboxTempo
    #: The index, counted from the oscillator's first beat, of the row's anchor.
    anchor: int
    until: dict[str, Any] | None = None
    written: dict[str, Any] = field(default_factory=dict[str, Any])

    def address(self, index: int) -> dict[str, Any]:
        """The address of beat *index* (from the oscillator's first) on this oscillator.

        Measures count from 1 at the first downbeat, beats from 1 within the
        measure: an oscillator entered on beat 3 of four labels its beats
        ``0|3``, ``0|4``, ``1|1``.
        """
        reached = self.start_beat - 1 + index
        measure = reached // self.numerator + (1 if self.start_beat == 1 else 0)
        return {self.id: {"measure": measure, "beat": reached % self.numerator + 1}}

    def label(self, index: int) -> int:
        """The beat label the count reaches at beat *index*."""
        return (self.start_beat - 1 + index) % self.numerator + 1


def _kept_beats(row: RekordboxTempo, following: Fraction | None) -> int | None:
    """How many beats *row* sounds before the row starting at *following*.

    A beat within half of the row's beat before *following* is that row's
    displaced anchor. ``None`` for the last row, which runs to the track's end.
    """
    if following is None:
        return None
    beat = row.beat_seconds
    reach = following - beat / 2 - row.inizio
    return 0 if reach < 0 else int(reach // beat) + 1


class RekordboxLoader(Loader[list[RekordboxTrack]]):
    """Parse the collection tracks in a Rekordbox XML export."""

    def __init__(self, *, seed: int | None = None) -> None:
        super().__init__(seed=seed)
        self._tracks: list[RekordboxTrack] = []
        #: The metric map of each track by its index, built once: it carries
        #: the ID of the track's timeline.
        self._metric_maps: dict[int, MetricMap] = {}

    @property
    def tracks(self) -> tuple[RekordboxTrack, ...]:
        """Return collection tracks in XML order."""
        return tuple(self._tracks)

    def clear(self) -> None:
        """Clear parsed tracks, their metric maps and shared source state."""
        super().clear()
        self._tracks.clear()
        self._metric_maps.clear()

    def _load_source(self, source: Source) -> list[RekordboxTrack]:
        with readable(source) as document:
            root = ET.parse(document).getroot()
        collection = root if root.tag == "COLLECTION" else root.find("COLLECTION")
        if collection is None:
            raise ValueError(
                f"Rekordbox XML {describe_source(source)} has no COLLECTION element"
            )
        return [
            self._parse_track(element, source.name)
            for element in collection.findall("TRACK")
        ]

    def _accept_source(
        self,
        path: Source,
        source_meta: dict[str, Any],
        payload: list[RekordboxTrack],
    ) -> None:
        super()._accept_source(path, source_meta, payload)
        self._tracks.extend(payload)

    @staticmethod
    def _parse_track(element: ET.Element, source_name: str | None) -> RekordboxTrack:
        attributes = element.attrib
        try:
            track_id = attributes["TrackID"]
            name = attributes["Name"]
            total_time = Fraction(attributes["TotalTime"])
        except KeyError as exc:
            raise ValueError(f"Collection TRACK is missing {exc.args[0]}") from exc

        tempos = tuple(
            RekordboxTempo(
                inizio=Fraction(child.attrib["Inizio"]),
                bpm=Fraction(child.attrib["Bpm"]),
                metro=child.attrib["Metro"],
                battito=int(child.attrib["Battito"]),
            )
            for child in element.findall("TEMPO")
        )
        if not tempos:
            raise ValueError(f"Rekordbox track {name!r} has no TEMPO grid")
        tempos = tuple(sorted(tempos, key=lambda tempo: tempo.inizio))
        for tempo in tempos:
            parts = tempo.metro.split("/")
            if not (
                len(parts) == 2
                and all(part.isdigit() and int(part) > 0 for part in parts)
            ):
                raise ValueError(
                    f"Rekordbox track {name!r} has Metro {tempo.metro!r}, which is no "
                    "meter numerator/denominator of positive integers"
                )
            if tempo.bpm <= 0:
                raise ValueError(f"Rekordbox track {name!r} has non-positive BPM")
            if not 1 <= tempo.battito <= tempo.numerator:
                raise ValueError(
                    f"Rekordbox track {name!r} has Battito {tempo.battito} "
                    f"outside meter {tempo.metro}"
                )

        average_bpm = attributes.get("AverageBpm")
        sample_rate = attributes.get("SampleRate")
        return RekordboxTrack(
            track_id=track_id,
            name=name,
            total_time=total_time,
            average_bpm=float(average_bpm) if average_bpm is not None else None,
            sample_rate=int(sample_rate) if sample_rate is not None else None,
            location=attributes.get("Location"),
            tempos=tempos,
            position_marks=tuple(
                dict(child.attrib) for child in element.findall("POSITION_MARK")
            ),
            source_name=source_name,
        )

    def create_timelines(self) -> list[Any]:
        """Create and structure one seconds timeline per collection track.

        Each timeline holds its track's metric map (:meth:`create_metric_maps`)
        as :attr:`~timetoalign.timelines.base.Timeline.metric_map`.
        """
        return [
            self._create_track_timeline(index)
            for index in range(len(self._loaded_tracks()))
        ]

    def create_timeline(self) -> Any:
        """Create the only loaded track, rejecting ambiguous collections."""
        return self._create_track_timeline(self._only_track("create_timeline"))

    def create_metric_maps(self) -> list[MetricMap]:
        """Create one metric map per collection track, in XML order.

        Each map states the track's beat grid (see the module): one meter per
        ``Metro``, one reading whose first oscillator starts at the first
        ``Inizio`` on ``Battito``, and a ``steady`` tempo map, on a float
        seconds axis. The map names the timeline :meth:`create_timelines`
        creates for the track, which holds it. Its IDs and the timeline's
        are minted from the loader's minter once per track, the timeline's
        first, whichever of the two methods is called first, so every call
        returns an equal map.

        Examples:
            >>> from timetoalign.testdata import ensure_data
            >>> from timetoalign.timelines.metric import MetricAddress
            >>> loader = RekordboxLoader.from_file(
            ...     ensure_data("audio") / "moriero_dj_set" / "rekordbox.xml"
            ... )
            >>> index = [track.name for track in loader.tracks].index("See Me Coming")
            >>> metric_map = loader.create_metric_maps()[index]
            >>> oscillator = metric_map.readings[0].oscillators[0]
            >>> oscillator.meter.to_dict()
            {'use': '4/4', 'start_beat': 3}
            >>> reading = metric_map.resolve()
            >>> reading.get_coordinate_for(MetricAddress.of({"measure": 1}, oscillator.id))
            Coordinate(0.832, seconds)
            >>> loader.create_timelines()[index].metric_map == metric_map
            True
        """
        return [
            self._track_metric_map(index) for index in range(len(self._loaded_tracks()))
        ]

    def create_metric_map(self) -> MetricMap:
        """Create the only loaded track's metric map (see :meth:`create_metric_maps`)."""
        return self._track_metric_map(self._only_track("create_metric_map"))

    def create_measure_maps(self) -> list[MeasureMap]:
        """Create one measure map per collection track, in XML order.

        The measures are those of the track's metric map, rendered at its
        beat layer and numbered across its oscillators: each measure holds
        the beats it counts, each of its note value, and the last measure
        runs from its downbeat to the track's ``TotalTime`` at the last
        tempo. A track whose grid opens off the downbeat starts with the
        partial measure 0. The measures are anchored in quarter notes, which
        a seconds timeline cannot carry, so the map is returned here instead
        of being attached to the track's timeline.

        The loader builds each track's floating measures without listing
        the bars that do not add up to their nominal length: on a beat
        grid these are millisecond rounding, not notation. To see them,
        build the lattice from a returned map yourself, which warns as for
        any score: ``QuartersToFloatingMeasures.from_measure_map(map)``.
        Every bar from one downbeat to the next states the offset 0 (the
        grid says where it begins), so a first bar a hair short of its
        nominal length is never read as an anacrusis; only the pickup of a
        grid opening on a later beat states an offset above 0.

        Raises:
            ValueError: If a track's grid sounds no beat before its end.
        """
        return [
            self._track_measures(track, self._id_minter.mint(MEASURE_MAP_PREFIX))[0]
            for track in self._loaded_tracks()
        ]

    def create_measure_map(self) -> MeasureMap:
        """Create the only loaded track's measure map.

        Raises:
            ValueError: If the track's grid sounds no beat before its end.
        """
        return self._track_measures(
            self._tracks[self._only_track("create_measure_map")],
            self._id_minter.mint(MEASURE_MAP_PREFIX),
        )[0]

    def create_bundle(self) -> AlignmentBundle:
        """Create an alignment bundle containing every collection track."""

        bundle = AlignmentBundle()
        for timeline in self.create_timelines():
            bundle.add_timeline(timeline)
        return bundle

    def _loaded_tracks(self) -> list[RekordboxTrack]:
        if not self._tracks:
            raise RuntimeError("No Rekordbox collection loaded. Call load() first.")
        return self._tracks

    def _only_track(self, method: str) -> int:
        """The index of the only loaded track, refusing an ambiguous collection."""
        if len(self._tracks) != 1:
            available = ", ".join(repr(track.name) for track in self._tracks) or "none"
            raise ValueError(
                f"{method}() requires exactly one Rekordbox collection track; "
                f"available names: {available}"
            )
        return 0

    # -- the metric map ------------------------------------------------------

    def _track_metric_map(self, index: int) -> MetricMap:
        """Track *index*'s metric map on its float seconds axis, built once.

        The first call mints the ID of the track's timeline, then the map's
        IDs; every later call, and the track's timeline, take the same map.
        """
        from timetoalign.core import NumberType, TimeUnit
        from timetoalign.timelines.factory import mint_timeline_id

        metric_map = self._metric_maps.get(index)
        if metric_map is None:
            metric_map = _metric_map(
                self._tracks[index],
                timeline=mint_timeline_id(TimeUnit.seconds, self._id_minter),
                number_type=NumberType.float,
                mint=self._id_minter.mint,
            )
            self._metric_maps[index] = metric_map
        return metric_map

    @classmethod
    def _track_measures(
        cls, track: RekordboxTrack, measure_map_id: str | None = None
    ) -> tuple[MeasureMap, list[Fraction]]:
        """Return the track's measure map and the seconds of its downbeats.

        Both come from the track's metric map rendered at its beat layer, on
        an exact seconds axis: the source writes its times as decimals, and
        the measures and anchors computed from them stay those decimals. The
        measure map takes *measure_map_id* (the loader mints one for a map
        it hands out); without one it mints its own.
        """
        from timetoalign.core import MeasureConstituent, NumberType
        from timetoalign.timelines import MeasureMap

        local = count(1)
        exact = _metric_map(
            track,
            timeline="track",
            number_type=NumberType.fraction,
            mint=lambda prefix: f"{prefix}_{next(local)}",
        )
        beats = _rendered_beats(exact, track.total_time)
        measures = _measures(beats, track)
        downbeats = [beat.seconds for beat in beats if beat.beat == 1]
        # A bar from one downbeat to the next starts where its bar starts: the
        # grid states its offset 0, so beat-grid rounding that leaves the
        # first bar short never reads as an anacrusis.
        measure_map = MeasureMap(
            measures,
            id=measure_map_id,
            zero_offsets=[
                str(index)
                for index, measure in enumerate(measures, start=1)
                if not isinstance(measure, MeasureConstituent)
            ],
        )
        return measure_map, downbeats

    def _create_track_timeline(self, index: int) -> Any:
        """Track *index*'s seconds timeline, holding the track's metric map."""
        from timetoalign.core import NumberType, TimeUnit
        from timetoalign.maps import SecondsToSamples, TableMap
        from timetoalign.timelines import ContinuousPhysicalTimeline

        track = self._tracks[index]
        metric_map = self._track_metric_map(index)
        measure_map, downbeats = self._track_measures(track)
        seconds, floating_measures = self._conversion_anchors(
            track, downbeats, measure_map
        )

        timeline = ContinuousPhysicalTimeline(
            length=float(track.total_time),
            unit=TimeUnit.seconds,
            number_type=NumberType.float,
            uid=metric_map.timeline,
            name=track.name,
            meta={
                "TrackID": track.track_id,
                "AverageBpm": track.average_bpm,
                "Location": track.location,
                "SampleRate": track.sample_rate,
                "POSITION_MARK": [dict(mark) for mark in track.position_marks],
            },
        )
        timeline.add_conversion_map(
            TableMap(
                x_values=seconds,
                y_values=floating_measures,
                source_unit=TimeUnit.seconds,
                target_unit=TimeUnit.floating_measures,
                name="rekordbox_floating_measures",
                uid=self._id_minter.mint(CMAP_PREFIX),
            )
        )
        if track.sample_rate is not None:
            timeline.add_conversion_map(
                SecondsToSamples(
                    sample_rate=track.sample_rate,
                    uid=self._id_minter.mint(CMAP_PREFIX),
                )
            )
        return timeline.add_metric_map(metric_map)

    @staticmethod
    def _conversion_anchors(
        track: RekordboxTrack,
        downbeats: list[Fraction],
        measure_map: MeasureMap,
    ) -> tuple[list[Fraction], list[Fraction]]:
        """The seconds and floating measures the track's fm conversion interpolates.

        Every downbeat reads its ordinal; every row's ``Inizio`` the bar it
        falls in plus its ``Battito`` share of the bar; zero is read back
        from the first row at its own tempo, and ``TotalTime`` through the
        measure map's floating-measure lattice.
        """
        from timetoalign.maps import QuartersToFloatingMeasures

        anchors: dict[Fraction, Fraction] = {}

        def anchor_of(row: RekordboxTempo) -> Fraction:
            """Read a row's anchor as a bar ordinal plus its beat offset."""
            bar_number = bisect_right(downbeats, row.inizio)
            return Fraction(bar_number) + Fraction(row.battito - 1, row.numerator)

        first = track.tempos[0]
        anchors[Fraction(0)] = anchor_of(first) - first.inizio / (
            first.beat_seconds * first.numerator
        )
        for row in track.tempos:
            anchors[row.inizio] = anchor_of(row)
        for index, instant in enumerate(downbeats, start=1):
            anchors[instant] = Fraction(index)

        # The bars come from a beat grid, not from notation: one that ends
        # at the track's end is short of its nominal length, which is no
        # doubt about the source, so the lattice is built without the
        # warning that lists such bars.
        x_values, y_values = QuartersToFloatingMeasures._lattice(
            measure_map, warn=False
        )
        canonical = QuartersToFloatingMeasures(x_values=x_values, y_values=y_values)
        total_quarters = measure_map.total_actual_length
        assert total_quarters is not None
        anchors[track.total_time] = Fraction(str(canonical(total_quarters)))

        result = sorted(anchors.items())
        return [item[0] for item in result], [item[1] for item in result]


# region The beat grid as a metric map


def _metric_map(
    track: RekordboxTrack,
    *,
    timeline: str,
    number_type: NumberType,
    mint: Callable[[str], str],
) -> MetricMap:
    """State the track's ``TEMPO`` rows as a metric map (see the module).

    Args:
        track: The parsed track.
        timeline: The ID of the timeline the map names.
        number_type: The number type of the seconds axis: ``float`` for the
            map a timeline carries, ``fraction`` for exact arithmetic on the
            source's decimals.
        mint: Gives the ID of each element, by prefix, in the order of the
            elements: the map, the reading, the oscillators, the tempo map.
    """
    from timetoalign.core import NumberType as Number
    from timetoalign.core import TimeUnit
    from timetoalign.timelines.metric import (
        METRIC_MAP_PREFIX,
        OSCILLATOR_PREFIX,
        READING_PREFIX,
        TEMPO_MAP_PREFIX,
        MetricMap,
    )

    def seconds(value: Fraction) -> Any:
        return float(value) if number_type is Number.float else number_to_json(value)

    def entry(at: Any, bpm: Fraction, denominator: int) -> dict[str, Any]:
        return {"at": at, "bpm": number_to_json(bpm), "per": [1, denominator]}

    metric_map_id = mint(METRIC_MAP_PREFIX)
    reading_id = mint(READING_PREFIX)
    meters: dict[str, dict[str, Any]] = {}
    oscillators: list[_Running] = []
    entries: list[dict[str, Any]] = []
    #: The rows since the last beat kept that sound no beat of their own.
    silent: list[RekordboxTempo] = []
    running: _Running | None = None
    #: The index on the running oscillator, and the seconds, of the last beat kept.
    last: tuple[int, Fraction] | None = None

    rows = track.tempos
    for position, row in enumerate(rows):
        following = rows[position + 1].inizio if position + 1 < len(rows) else None
        kept = _kept_beats(row, following)
        meters.setdefault(
            row.metro,
            {
                "layers": [
                    {"pulse": [1, row.denominator], "role": "beat"},
                    {"grouping": row.numerator, "role": "measure"},
                ]
            },
        )
        stated = entry(seconds(row.inizio), row.bpm, row.denominator)
        if kept == 0 and running is None:
            entries.append(stated)
            continue
        if kept == 0:
            silent.append(row)
            continue
        if running is None:
            running = _Running(
                id=mint(OSCILLATOR_PREFIX),
                meter=row.metro,
                numerator=row.numerator,
                start_beat=row.battito,
                row=row,
                anchor=0,
            )
            running.written["from"] = seconds(row.inizio)
            oscillators.append(running)
            entries.append(stated)
        else:
            assert last is not None  # only the last row keeps no count of its beats
            index, sounded = last
            anchor = index + 1
            beat = running.row.beat_seconds
            if silent or sounded + beat != row.inizio:
                entries.append(
                    entry(
                        seconds(sounded),
                        _held_beat_rate(running.row, sounded, silent, row),
                        running.row.denominator,
                    )
                )
            for quiet in silent:
                entries.append(
                    entry(seconds(quiet.inizio), quiet.bpm, quiet.denominator)
                )
            silent = []
            if row.metro == running.meter and row.battito == running.label(anchor):
                running.row, running.anchor = row, anchor
            else:
                place = running.address(anchor)
                running.until = place
                running = _Running(
                    id=mint(OSCILLATOR_PREFIX),
                    meter=row.metro,
                    numerator=row.numerator,
                    start_beat=row.battito,
                    row=row,
                    anchor=0,
                )
                running.written["from"] = place
                oscillators.append(running)
            entries.append(stated)
        if kept is not None:
            last = (
                running.anchor + kept - 1,
                row.inizio + (kept - 1) * row.beat_seconds,
            )

    plural = "" if len(rows) == 1 else "s"
    form: dict[str, Any] = {
        "id": metric_map_id,
        "timeline": timeline,
        "meters": meters,
        "readings": [
            {
                "id": reading_id,
                "provenance": [
                    {
                        "method": "imported",
                        **(
                            # The file name as a reference: a space is no IRI
                            # character.
                            {"basis": [quote(track.source_name)]}
                            if track.source_name
                            else {}
                        ),
                        "note": f"the TEMPO row{plural}",
                    }
                ],
                "oscillators": [_oscillator(item) for item in oscillators],
            }
        ],
        "tempo_maps": [
            {"id": mint(TEMPO_MAP_PREFIX), "kind": "steady", "entries": entries}
        ],
    }
    return MetricMap.from_dict(form, unit=TimeUnit.seconds, number_type=number_type)


def _oscillator(running: _Running) -> dict[str, Any]:
    meter: Any = (
        running.meter
        if running.start_beat == 1
        else {"use": running.meter, "start_beat": running.start_beat}
    )
    written: dict[str, Any] = {"id": running.id, "meter": meter, **running.written}
    if running.until is not None:
        written["until"] = running.until
    return written


def _held_beat_rate(
    sounding: RekordboxTempo,
    sounded: Fraction,
    silent: list[RekordboxTempo],
    anchoring: RekordboxTempo,
) -> Fraction:
    """The rate, in beats of *sounding* a minute, of the beat held until the next anchor.

    The beat sounded at *sounded* lasts until *anchoring*'s ``Inizio``; the
    rows in between that sound no beat (*silent*) hold their own rates from
    their ``Inizio`` on, so the held rate covers what they leave of the beat.

    Raises:
        ValueError: If the silent rows alone reach past the beat.
    """
    per = Fraction(1, sounding.denominator)
    left = per
    for quiet, ends in zip(
        silent, [*(item.inizio for item in silent[1:]), anchoring.inizio]
    ):
        left -= (ends - quiet.inizio) * quiet.bpm / (60 * quiet.denominator)
    opens = silent[0].inizio if silent else anchoring.inizio
    if left <= 0:
        raise ValueError(
            f"The TEMPO rows from {float(opens)} s on reach past the beat at "
            f"{float(sounded)} s before the next anchor at {float(anchoring.inizio)} s"
        )
    # A beat of `per` lasting (opens - sounded) / left * per seconds.
    return Fraction(60) * left / ((opens - sounded) * per)


def _rendered_beats(metric_map: MetricMap, end: Fraction) -> list[_Beat]:
    """The beats of the map's reading before *end*, numbered across its oscillators.

    Each oscillator after the first continues the measure the beats before
    it left open when it enters off the downbeat, and opens the next one
    when it enters on it.
    """
    from timetoalign.core import Coordinate, TimeUnit

    resolved = metric_map.resolve()
    stop = Coordinate(end, TimeUnit.seconds, number_type=metric_map.number_type)
    beats: list[_Beat] = []
    for oscillator in resolved.oscillators:
        meter = metric_map.definition(oscillator.meter, "meter")
        assert meter is not None
        pulse, grouping = meter.layers[0].pulse, meter.layers[1].grouping
        assert isinstance(pulse, int | Fraction) and isinstance(grouping, int)
        pulse = Fraction(pulse)
        offset = beats[-1].measure if beats else 0
        for time, address in resolved.get_addressed_ticks(
            "beat", oscillator=oscillator.id, end=stop
        ):
            counts = dict(address.counts)
            beats.append(
                _Beat(
                    seconds=Fraction(time.value),
                    measure=offset + counts["measure"],
                    beat=counts["beat"],
                    quarters=4 * pulse,
                    signature=f"{grouping}/{pulse.denominator}",
                    nominal=4 * pulse * grouping,
                )
            )
    return beats


def _measures(beats: list[_Beat], track: RekordboxTrack) -> list[Any]:
    """The measures the rendered beats fall in, their lengths in quarters.

    A measure runs from its first beat to the next measure's first beat, the
    last one to ``TotalTime``. Its length in quarters is that stretch read at
    the rate of the ``TEMPO`` row in force at each moment
    (:func:`_quarters_between`), so a bar across which a row moves its
    anchor is a little longer or shorter than its four beats. Measure 0, the
    part of a bar before the first downbeat, lies at the offset of its first
    beat's label.

    Raises:
        ValueError: If the grid sounds no beat before the track's end.
    """
    from timetoalign.core import Measure

    if not beats:
        raise ValueError("A Rekordbox track's grids state no measures")
    grouped = [
        list(members) for _, members in groupby(beats, key=lambda beat: beat.measure)
    ]
    bounds = [group[0].seconds for group in grouped[1:]] + [track.total_time]
    measures: list[Any] = []
    for held, bound in zip(grouped, bounds, strict=True):
        first = held[0]
        offset = (
            (first.beat - 1) * first.quarters if first.measure == 0 else Fraction(0)
        )
        measures.append(
            Measure.from_values(
                number=first.measure,
                time_signature=first.signature,
                nominal_length=first.nominal,
                actual_length=_quarters_between(track.tempos, first.seconds, bound),
                offset_within_measure=offset,
            )
        )
    return measures


def _quarters_between(
    rows: tuple[RekordboxTempo, ...], start: Fraction, end: Fraction
) -> Fraction:
    """The quarters from *start* to *end* seconds at the rates the rows state.

    Each row's rate holds from its ``Inizio`` to the next row's; before the
    first row, the first row's.
    """
    quarters = Fraction(0)
    for position, row in enumerate(rows):
        opens = start if position == 0 else max(start, row.inizio)
        closes = (
            end if position + 1 == len(rows) else min(end, rows[position + 1].inizio)
        )
        if closes > opens:
            quarters += (closes - opens) * row.bpm * 4 / (60 * row.denominator)
    return quarters


# endregion
