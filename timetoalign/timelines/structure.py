"""Immutable measure maps: a notation's measures, their lengths and their succession."""

from __future__ import annotations

import json
import warnings
from collections.abc import Iterable, Iterator, Mapping
from copy import deepcopy
from fractions import Fraction
from os import PathLike
from pathlib import Path
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, ClassVar

from timetoalign.core import (
    BeatPolicy,
    Measure,
    MeasureConstituent,
    SplitIrregularMeasure,
    SplitRegularMeasure,
)
from timetoalign.core.fields import join_row_member
from timetoalign.core.ids import (
    MEASURE_MAP_PREFIX,
    IdMinter,
    _OpenObject,
    content_minter,
    validate_id,
)
from timetoalign.core.time import (
    number_from_json,
    number_to_json,
    struct_to_rational,
)
from timetoalign.timelines.manifest import read_id, read_meta, read_name, require_object

if TYPE_CHECKING:
    from timetoalign.loader.score.stores.measures import MeasureData


_ROW_KEYS = (
    "ID",
    "count",
    "qstamp",
    "number",
    "name",
    "time_signature",
    "nominal_length",
    "actual_length",
    "start_repeat",
    "end_repeat",
    "next",
    "volta",
    "offset_within_measure",
)
"""Measure Map standard keys plus the ``volta`` and ``offset_within_measure`` extensions."""

_QUARTER_KEYS = frozenset(
    {"qstamp", "nominal_length", "actual_length", "offset_within_measure"}
)


def _row_quarters(row: Mapping[str, Any], key: str) -> Fraction | None:
    """Read one quarter-note value of a document row exactly.

    Rows carry the TimeToShare JSON number forms only, read by
    :func:`~timetoalign.core.time.number_from_json`; a JSON float becomes
    its exact binary fraction, never a guessed ratio.
    """
    value = row.get(key)
    return None if value is None else Fraction(number_from_json(value))


def _successor_offset(offset: Fraction | None) -> Fraction | None:
    """Return the ``offset_within_measure`` of the default successor of a row stating *offset*.

    A default successor keeps a stated 0, so a run of measures stating 0
    reads from its first row as a run stating none does; it states no offset
    after a row stating an offset above 0 or none.
    """
    return Fraction(0) if offset is not None and offset == 0 else None


def _is_cadenza(signature: str | None) -> bool:
    return signature is not None and str(signature).lower() == "cadenza"


def _signature_length(signature: str | None) -> Fraction | None:
    """Return the nominal length a metered signature implies, else ``None``."""
    if signature is None or _is_cadenza(signature):
        return None
    return BeatPolicy.from_time_signature(str(signature)).span


def _reconciled_qstamp(
    stated: Fraction | None, derived: Fraction | None, label: object
) -> Fraction | None:
    """Return the qstamp a measure keeps, warning when the stated one disagrees.

    The position derived from printed order and preceding actual lengths
    wins; a stated qstamp survives only where no position can be derived.
    """
    if stated is None or derived is None:
        return derived if stated is None else stated
    if stated != derived:
        warnings.warn(
            f"Measure {label!r} supplies qstamp {stated}, but prefix-summing "
            f"actual lengths computes {derived}",
            stacklevel=3,
        )
    return derived


def _table_successors(value: Any) -> list[int] | None:
    """Read successor counts from a measure table's comma-separated text.

    Measure tables spell the end of the piece ``-1``; it names no measure and
    is dropped, so ``"-1"`` reads as no successor at all.
    """
    if value is None or value == "":
        return None
    text = str(value).strip().strip("()[]")
    parts = [int(part.strip()) for part in text.split(",") if part.strip()]
    return [part for part in parts if part != -1]


class MeasureMap(_OpenObject):
    """An immutable sequence of measures in printed order.

    A measure's ``id`` is its Measure Map row ``ID``: ``str(count)`` unless a
    source states another, and ``next`` names successors by these IDs. A
    map states every successor explicitly: a measure built without ``next``
    is followed by the next measure in printed order, and the last one by
    none.

    In a manifest a measure map is an entry of ``measure_maps``: an ``id``,
    an optional ``name`` and ``meta``, and its compressed ``rows``. A map
    built without an id mints one with the prefix ``measure_map`` when it is
    built, which every manifest it is written in names. Identity takes no part in equality, nor
    do the keys of each row that the row form does not define, which a map
    read from a manifest keeps by measure and writes back in that measure's
    row: two maps are equal when their measures are and each measure states
    the same offset (below).

    A map tells a stated offset of 0 from an absent one
    (:meth:`stated_offset`): a measures table stating ``mc_offset`` 0 says
    that the measure begins where its bar begins, an upbeat of a Humdrum,
    MEI or MusicXML file says nothing about where it lies in its bar. Only a
    :class:`MeasureConstituent` carries an offset, so the map holds the ids
    of its measures stating 0 itself. A stated 0 is kept as stated wherever
    it stands, because it can change a reading anywhere: on the first
    measure it decides whether floating measures read an anacrusis, and on
    a later one it keeps a measure that completes the bar before it apart
    from that bar, where a measure stating no offset joins it (see
    :meth:`QuartersToFloatingMeasures.from_measure_map
    <timetoalign.maps.interval.QuartersToFloatingMeasures.from_measure_map>`).
    Equality therefore compares the statement of every measure: a map whose
    measures state 0 differs from the same measures stating none, and
    survives the round trip through its rows. In the rows a default
    successor keeps the stated 0 of the row before it, so a run of measures
    stating 0 is written as its first row, and a row stating no offset after
    one stating 0 writes ``offset_within_measure`` ``null``
    (:meth:`expand_rows`, :meth:`to_rows`).
    """

    _dict_keys: ClassVar[tuple[str, ...]] = ("id", "name", "meta", "rows")
    _manifest_path: ClassVar[tuple[str, ...]] = ("measure_maps",)

    _unknown_row_keys: Mapping[str, Mapping[str, Any]] = MappingProxyType({})
    _zero_offsets: frozenset[str] = frozenset()
    _id: str
    _name: str | None
    _meta: Mapping[str, Any]

    @classmethod
    def from_measure_data(cls, data: MeasureData) -> MeasureMap:
        """Build the canonical measure structure described by loaded rows.

        The map holds what the rows state and nothing inferred. A measure's
        ``number`` is the row's ``mn_int`` and its ``name`` the row's ``mn``;
        a row stating neither builds an unnumbered measure (``number`` and
        ``name`` ``None``), as a measure its source leaves unnumbered (an MEI
        ``<measure>`` without ``@n``), never one numbered by its count. A
        row's ``mc_offset`` is its offset in whole notes, a stated 0 kept as
        stated (:meth:`stated_offset` answers 0); a row stating none states no
        offset (``None``). A short first measure therefore keeps the offset
        its source states: an upbeat of an eighth in 2/2 lies at 7/2 quarters
        where a DCML measures table states it so, and states none where a
        Humdrum or MusicXML source states none. Floating measures read such
        an opening by their own convention (see :meth:`QuartersToFloatingMeasures.from_measure_map
        <timetoalign.maps.interval.QuartersToFloatingMeasures.from_measure_map>`),
        and :meth:`with_anacrusis_offsets` writes that reading into a new map.

        Args:
            data: Normalized measure-event rows from a score loader.

        Returns:
            The immutable measure map represented by the rows.

        Raises:
            ValueError: If the data is empty or lacks required exact positions
                and durations.
        """
        rows = list(data)
        if not rows:
            raise ValueError("Cannot build a MeasureMap from empty measure data")
        expanded: list[dict[str, Any]] = []
        signature: str | None = None
        for index, row in enumerate(rows, start=1):
            if row.get("timesig"):
                signature = str(row["timesig"])
            if row.get("duration") is None:
                raise ValueError(f"Measure row {index} states no actual length")
            actual = Fraction(struct_to_rational(row["duration"]))
            count = int(row.get("mc") or index)
            number = row.get("mn_int")
            offset = row.get("mc_offset")
            expanded.append(
                {
                    "ID": row.get("mm_id") or str(count),
                    "count": count,
                    "qstamp": (
                        Fraction(struct_to_rational(row["start"]))
                        if row.get("start") is not None
                        else None
                    ),
                    "number": int(number) if number is not None else None,
                    "name": str(row["mn"]) if row.get("mn") is not None else None,
                    "time_signature": signature,
                    "nominal_length": (
                        actual
                        if _is_cadenza(signature)
                        else _signature_length(signature)
                    ),
                    "actual_length": actual,
                    "start_repeat": bool(row.get("start_repeat", False)),
                    "end_repeat": bool(row.get("end_repeat", False)),
                    "next": _table_successors(row.get("next")),
                    "volta": join_row_member(row, "volta"),
                    # Measure tables state the offset in whole notes.
                    "offset_within_measure": (
                        Fraction(str(offset)) * 4 if offset not in (None, "") else None
                    ),
                }
            )
        return cls.from_expanded_rows(expanded)

    @classmethod
    def from_verovio_timemap(
        cls,
        path: str | PathLike[str],
        *,
        id: str | None = None,  # noqa: A002 - the manifest's key
        name: str | None = None,
        seed: int | None = None,
    ) -> MeasureMap:
        """Build the measures of a Verovio timemap JSON file.

        A Verovio timemap is a JSON list of entries, each carrying a
        ``qstamp`` (absolute position in quarter notes). An entry that
        begins a measure also carries ``measureOn`` (the bar's xml:id) and
        a ``meterSig`` of the form ``"<measure number> <signature>"``
        (``"1 12/8"``). Each such entry gives one measure, in file order:
        its ``qstamp`` the entry's, its ``number`` the integer of the
        first token and its ``name`` that token verbatim, its
        ``actual_length`` the distance to the next measure's ``qstamp``,
        the last measure's to the ``qstamp`` of the final entry. A
        ``qstamp`` is read from its decimal text, so ``0.5`` is exactly
        ``1/2``. Its ``time_signature`` is the second token of ``meterSig``
        as the timemap spells it, and its ``nominal_length`` the length that
        signature gives, so a first measure shorter than its signature (a
        pickup) is a measure of irregular length. An entry whose
        ``meterSig`` states no signature leaves the measure the signature of
        the one before it.

        Args:
            path: The timemap JSON file.
            id: The map's id, as the constructor takes it.
            name: The map's display name, as the constructor takes it.
            seed: The seed of the minter of the id when *id* is None.

        Returns:
            The measure map of the timemap's measures.

        Raises:
            ValueError: If the timemap holds no ``measureOn`` entry.
        """
        timemap = json.loads(Path(path).read_text(encoding="utf-8"))
        starts: list[Fraction] = []
        labels: list[str] = []
        signatures: list[str | None] = []
        for entry in timemap:
            if "measureOn" in entry:
                starts.append(Fraction(str(entry["qstamp"])))
                tokens = str(entry["meterSig"]).split(maxsplit=1)
                labels.append(tokens[0])
                signatures.append(tokens[1].strip() if len(tokens) > 1 else None)
        if not starts:
            raise ValueError(
                "Verovio timemap contains no measure boundaries (no "
                "'measureOn' entries)."
            )
        ends = [*starts[1:], Fraction(str(timemap[-1]["qstamp"]))]
        rows: list[dict[str, Any]] = []
        for count, (start, end, label, signature) in enumerate(
            zip(starts, ends, labels, signatures, strict=True), start=1
        ):
            row: dict[str, Any] = {
                "count": count,
                "qstamp": number_to_json(start),
                "number": int(label),
                "name": label,
                "actual_length": number_to_json(end - start),
            }
            if signature is not None:
                row["time_signature"] = signature
            rows.append(row)
        return cls.from_rows(rows, id=id, name=name, seed=seed)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> MeasureMap:
        """Restore a map from its ``measure_maps`` entry.

        The entry holds the map's ``id``, an optional ``name`` and ``meta``
        and its ``rows``: a non-empty list of compressed Measure Map rows,
        each carrying ``count`` or ``ID``, with a non-negative ``qstamp`` and
        a strictly positive ``actual_length`` and ``nominal_length`` where it
        states them. A row's keys outside the row form are kept and
        written back in that measure's row, and the entry's own unknown keys
        with the entry.

        Args:
            data: A ``measure_maps`` entry.

        Returns:
            The restored immutable measure map.

        Raises:
            ValueError: If *data* is no object holding ``id`` and ``rows``,
                the id is invalid, ``rows`` is not a non-empty row list, a row
                carries neither ``count`` nor ``ID``, states a negative
                ``qstamp`` or a length that is not positive, or breaks a rule
                of :meth:`expand_rows`.
        """
        require_object(data, "a measure map", ("id", "rows"))
        measure_map_id = read_id(data["id"], "a measure map")
        what = f"measure map {measure_map_id!r}"
        rows = data["rows"]
        if not isinstance(rows, list) or not rows:
            raise ValueError(
                f"the rows of {what} must be a non-empty list of Measure Map rows"
            )
        for position, row in enumerate(rows, start=1):
            if not isinstance(row, dict):
                raise ValueError(f"Measure Map row {position} is not an object")
            if "count" not in row and "ID" not in row:
                raise ValueError(
                    f"Measure Map row {position} carries neither count nor ID"
                )
            qstamp = _row_quarters(row, "qstamp")
            if qstamp is not None and qstamp < 0:
                raise ValueError(
                    f"Measure Map row {position} states a negative qstamp {qstamp}"
                )
            for key in ("actual_length", "nominal_length"):
                length = _row_quarters(row, key)
                if length is not None and length <= 0:
                    raise ValueError(
                        f"Measure Map row {position} states {key} {length}, which "
                        "is not positive"
                    )
        measure_map = cls.from_rows(rows, keep_unknown_keys=True, id=measure_map_id)
        measure_map._name = read_name(data, what)
        measure_map._meta = read_meta(data, what)
        measure_map._keep_unknown_keys(data)
        return measure_map

    @classmethod
    def expand_rows(
        cls, rows: Iterable[Mapping[str, Any]], *, keep_unknown_keys: bool = False
    ) -> list[dict[str, Any]]:
        """Expand compressed Measure Map rows into canonical full rows.

        Rows are in their document form: quarter-note values are JSON numbers
        or Fraction pairs (``number_from_json``), ``next`` is a list of row
        ``ID`` strings or ``count`` integers, and ``volta`` is a pass number
        or a list of them, kept as the row states it. Omitted rows are restored as
        default successors of the row before them (count, number and qstamp
        advance, actual length becomes the nominal length, the name is the
        number, repeats clear, ``volta`` is unset, ``offset_within_measure``
        is 0 where the row before states 0 and unset otherwise, ``next`` is
        the following row, none for the last row). A stated row takes the
        default successor's value for every key it leaves out, so a row
        without ``offset_within_measure`` after a row stating 0 states 0; a
        row stating ``offset_within_measure`` ``null`` states no offset.

        Args:
            rows: Compressed or full rows in Measure Map order.
            keep_unknown_keys: Keep every key outside the row form on its
                expanded row under ``"unknown_keys"`` instead of refusing it:
                the document form of a manifest.

        Returns:
            Full rows with exact quarter-note values, ``ID`` strings and
            ``next`` as row counts (``[]`` for the last row by default);
            ``offset_within_measure`` is ``None`` where a row states none,
            ``number`` and ``name`` ``None`` where a row states ``number``
            ``None`` (an unnumbered measure) and no name.

        Raises:
            ValueError: If a row uses an unknown key (unless kept), a number in another
                form, a count that does not increase, an ``ID`` stated twice,
                a ``next`` naming no row, a negative offset, or contradicts
                derived signatures.

        Warns:
            UserWarning: If a stated qstamp disagrees with the derived one;
                the derived qstamp is kept.
        """
        allowed = set(_ROW_KEYS)
        source = [dict(row) for row in rows]
        for row in source:
            unknown = sorted(set(row) - allowed)
            if unknown and not keep_unknown_keys:
                raise ValueError(f"Unknown Measure Map row key {unknown[0]!r}")
            if "ID" in row and not isinstance(row["ID"], str):
                raise ValueError(f"Measure Map ID {row['ID']!r} is not a string")
            if "next" in row and not isinstance(row["next"], list):
                raise ValueError(f"Measure Map next {row['next']!r} is not a list")
        if not source:
            return []

        fill_key = "count" if any("count" in row for row in source) else "number"
        sparse: list[dict[str, Any]] = []
        previous_fill: int | None = None
        previous_number: int | None = None
        inherited_signature: str | None = None
        inherited_nominal: Fraction | None = None

        for stated in source:
            row = dict(stated)
            raw_fill = row.get(fill_key)
            if raw_fill is None:
                if previous_fill is None:
                    nominal_probe = _row_quarters(row, "nominal_length")
                    if nominal_probe is None:
                        nominal_probe = _signature_length(row.get("time_signature"))
                    actual_probe = _row_quarters(row, "actual_length")
                    fill = 1
                    if (
                        fill_key == "number"
                        and actual_probe is not None
                        and nominal_probe is not None
                        and actual_probe < nominal_probe
                    ):
                        fill = 0
                else:
                    fill = previous_fill + 1
            else:
                fill = int(raw_fill)
                if (
                    fill_key == "count"
                    and previous_fill is not None
                    and fill <= previous_fill
                ):
                    raise ValueError(
                        f"Measure Map count {fill} does not increase after count "
                        f"{previous_fill}"
                    )

            if previous_fill is not None and fill > previous_fill + 1:
                for missing in range(previous_fill + 1, fill):
                    inserted: dict[str, Any] = {fill_key: missing}
                    if previous_number is not None:
                        inserted["number"] = previous_number + (missing - previous_fill)
                    if inherited_signature is not None:
                        inserted["time_signature"] = inherited_signature
                    if inherited_nominal is not None:
                        inserted["nominal_length"] = number_to_json(inherited_nominal)
                        inserted["actual_length"] = number_to_json(inherited_nominal)
                    sparse.append(inserted)
            row.setdefault(fill_key, fill)
            sparse.append(row)
            previous_fill = fill
            if row.get("number") is not None:
                previous_number = int(row["number"])

            if "time_signature" in row:
                inherited_signature = row["time_signature"]
            stated_nominal = _row_quarters(row, "nominal_length")
            if stated_nominal is not None:
                inherited_nominal = stated_nominal
            elif inherited_signature is not None:
                inherited_nominal = _signature_length(inherited_signature)

        expanded: list[dict[str, Any]] = []
        current_signature: str | None = None
        qstamp: Fraction | None = Fraction(0)
        previous_offset: Fraction | None = None
        for position, stated in enumerate(sparse, start=1):
            if "count" in stated and int(stated["count"]) != position:
                raise ValueError(
                    f"Measure Map count {stated['count']} disagrees with "
                    f"expanded position {position}"
                )
            if "time_signature" in stated:
                current_signature = stated["time_signature"]
            signature = current_signature
            cadenza = _is_cadenza(signature)

            nominal = _row_quarters(stated, "nominal_length")
            actual = _row_quarters(stated, "actual_length")
            if nominal is None and cadenza:
                if actual is None:
                    raise ValueError("A cadenza measure must state actual_length")
                nominal = actual
            elif nominal is None:
                nominal = _signature_length(signature)
            elif signature is not None and not cadenza:
                signature_length = _signature_length(signature)
                if nominal != signature_length:
                    row_number = stated.get("number", stated.get(fill_key, position))
                    raise ValueError(
                        f"Measure Map row number {row_number} states signature "
                        f"{signature!r} with length {signature_length}, but states "
                        f"nominal_length {nominal}"
                    )
            if actual is None:
                actual = nominal
            offset = (
                _row_quarters(stated, "offset_within_measure")
                if "offset_within_measure" in stated
                else _successor_offset(previous_offset)
            )
            if offset is not None and offset < 0:
                raise ValueError(
                    f"Measure Map offset_within_measure {offset} at count {position} "
                    "is negative"
                )

            if "number" in stated:
                number = None if stated["number"] is None else int(stated["number"])
            elif (
                fill_key == "count"
                and position == 1
                and actual is not None
                and nominal is not None
                and actual < nominal
            ):
                number = 0
            else:
                number = int(stated.get(fill_key, position))
            row = {
                "ID": stated.get("ID", str(position)),
                "count": position,
                "qstamp": _reconciled_qstamp(
                    _row_quarters(stated, "qstamp"),
                    qstamp,
                    stated.get("ID", str(position)),
                ),
                "number": number,
                "name": (
                    str(stated["name"])
                    if stated.get("name") is not None
                    else None if number is None else str(number)
                ),
                "time_signature": signature,
                "nominal_length": nominal,
                "actual_length": actual,
                "start_repeat": bool(stated.get("start_repeat", False)),
                "end_repeat": bool(stated.get("end_repeat", False)),
                "next": stated.get("next"),
                "volta": stated.get("volta"),
                "offset_within_measure": offset,
            }
            unknown_keys = {
                key: deepcopy(value)
                for key, value in stated.items()
                if key not in allowed
            }
            if unknown_keys:
                row["unknown_keys"] = unknown_keys
            expanded.append(row)
            qstamp = None if qstamp is None or actual is None else qstamp + actual
            previous_offset = offset

        counts_by_id: dict[str, int] = {}
        for row in expanded:
            if row["ID"] in counts_by_id:
                raise ValueError(f"Measure Map ID {row['ID']!r} is stated twice")
            counts_by_id[row["ID"]] = row["count"]
        for index, row in enumerate(expanded):
            if row["next"] is None:
                row["next"] = [index + 2] if index + 1 < len(expanded) else []
                continue
            successors: list[int] = []
            for entry in row["next"]:
                if isinstance(entry, str):
                    if entry not in counts_by_id:
                        raise ValueError(
                            f"Measure Map next {entry!r} at count {row['count']} "
                            "names no row ID"
                        )
                    successors.append(counts_by_id[entry])
                elif isinstance(entry, int) and not isinstance(entry, bool):
                    if not 1 <= entry <= len(expanded):
                        raise ValueError(
                            f"Measure Map next {entry} at count {row['count']} lies "
                            f"beyond the last row (count {len(expanded)})"
                        )
                    successors.append(entry)
                else:
                    raise ValueError(
                        f"Measure Map next {entry!r} is neither an ID nor a count"
                    )
            row["next"] = successors
        return expanded

    @classmethod
    def from_rows(
        cls,
        rows: Iterable[Mapping[str, Any]],
        *,
        keep_unknown_keys: bool = False,
        id: str | None = None,  # noqa: A002 - the manifest's key
        name: str | None = None,
        seed: int | None = None,
    ) -> MeasureMap:
        """Build a measure map from Measure Map authoring rows.

        Args:
            rows: Compressed or full rows in their document form.
            keep_unknown_keys: Keep each row's keys outside the row form,
                written back in that measure's row, instead of refusing them.
            id: The map's id, as the constructor takes it.
            name: The map's display name, as the constructor takes it.
            seed: The seed of the minter of the id when *id* is None.

        Returns:
            The exact immutable measure map represented by the rows.

        Raises:
            ValueError: If rows are invalid (see :meth:`expand_rows`); a
                tempo is no key of a row: it belongs to a tempo map of the
                timeline's metric map.
        """
        expanded = cls.expand_rows(rows, keep_unknown_keys=keep_unknown_keys)
        return cls.from_expanded_rows(expanded, id=id, name=name, seed=seed)

    @classmethod
    def from_expanded_rows(
        cls,
        rows: Iterable[Mapping[str, Any]],
        *,
        id: str | None = None,  # noqa: A002 - the manifest's key
        name: str | None = None,
        seed: int | None = None,
    ) -> MeasureMap:
        """Build measures from full rows whose ``next`` holds row counts.

        Every lane ends here: rows from :meth:`expand_rows`, which a loader
        may complete first, and rows read from a score loader's measure
        table. Each measure is classified by :meth:`Measure.from_values`;
        ``next`` counts become row IDs. A row's ``"unknown_keys"`` are kept
        for that measure's row. A row's ``offset_within_measure`` of ``None``
        states no offset, and one of 0 states 0 (:meth:`stated_offset`).

        Args:
            rows: Full rows with the keys :meth:`expand_rows` returns.
            id: The map's id, as the constructor takes it.
            name: The map's display name, as the constructor takes it.
            seed: The seed of the minter of the id when *id* is None.

        Returns:
            The measure map the rows describe.

        Raises:
            ValueError: If a ``next`` count names no row.
        """
        source = list(rows)
        ids_by_count = {row["count"]: row["ID"] for row in source}
        measures: list[Measure] = []
        for row in source:
            successors: tuple[str, ...] | None = None
            if row["next"] is not None:
                unknown = [count for count in row["next"] if count not in ids_by_count]
                if unknown:
                    raise ValueError(
                        f"Measure {row['ID']!r} names successor count {unknown[0]}, "
                        "which no measure has"
                    )
                successors = tuple(ids_by_count[count] for count in row["next"])
            measures.append(
                Measure.from_values(
                    id=row["ID"],
                    count=row["count"],
                    qstamp=row["qstamp"],
                    number=row["number"],
                    name=row["name"],
                    time_signature=row["time_signature"],
                    nominal_length=row["nominal_length"],
                    actual_length=row["actual_length"],
                    start_repeat=row["start_repeat"],
                    end_repeat=row["end_repeat"],
                    next=successors,
                    volta=row["volta"],
                    offset_within_measure=row["offset_within_measure"],
                )
            )
        measure_map = cls(
            measures,
            id=id,
            name=name,
            seed=seed,
            zero_offsets=[
                row["ID"]
                for row in source
                if row["offset_within_measure"] is not None
                and row["offset_within_measure"] == 0
            ],
        )
        measure_map._unknown_row_keys = {
            row["ID"]: row["unknown_keys"] for row in source if row.get("unknown_keys")
        }
        return measure_map

    def __init__(
        self,
        measures: Iterable[Measure],
        *,
        id: str | None = None,  # noqa: A002 - the manifest's key
        name: str | None = None,
        meta: Mapping[str, Any] | None = None,
        seed: int | None = None,
        zero_offsets: Iterable[str] = (),
    ) -> None:
        """Normalize an immutable sequence of measures.

        Args:
            measures: Measures in printed order.
            id: The map's id in a manifest, kept verbatim. When None, an id
                with the prefix ``measure_map`` is minted: from
                ``IdMinter(seed)`` with *seed*, else from the content minter
                of the name and the measures (each as its ``repr``).
            name: The map's display name.
            meta: The map's free metadata.
            seed: The seed of the minter of the id when *id* is None; not
                stored.
            zero_offsets: The ids of the measures whose source states an
                offset of 0 within their bar (see :meth:`stated_offset`).

        Raises:
            ValueError: If measure identifiers are not unique, a ``next``
                names no measure of the map, *id* is not a valid id, or an id
                of *zero_offsets* names no measure of the map or a
                :class:`MeasureConstituent`, whose offset is above 0.

        Warns:
            UserWarning: If a stated count or qstamp disagrees with the value
                derived from printed order and preceding actual lengths.
        """
        source = tuple(measures)
        ids = [
            measure.id or str(count) for count, measure in enumerate(source, start=1)
        ]
        if len(ids) != len(set(ids)):
            raise ValueError("Measure IDs must be unique within a MeasureMap")
        known = set(ids)
        normalized: list[Measure] = []
        running: Fraction | None = Fraction(0)
        for count, (measure_id, measure) in enumerate(zip(ids, source), start=1):
            if measure.count is not None and measure.count != count:
                warnings.warn(
                    f"Measure {measure_id!r} supplies count {measure.count}, "
                    f"but printed order computes {count}",
                    stacklevel=2,
                )
            successors = measure.next
            if successors is None:
                successors = (ids[count],) if count < len(ids) else ()
            unknown = [successor for successor in successors if successor not in known]
            if unknown:
                raise ValueError(
                    f"Measure {measure_id!r} names successor {unknown[0]!r}, "
                    "which no measure of the map has"
                )
            normalized.append(
                measure.model_copy(
                    update={
                        "id": measure_id,
                        "count": count,
                        "qstamp": _reconciled_qstamp(
                            measure.qstamp, running, measure_id
                        ),
                        "next": successors,
                    }
                )
            )
            if running is not None:
                running = (
                    running + measure.actual_length
                    if measure.actual_length is not None
                    else None
                )
        self._measures = tuple(normalized)
        self._zero_offsets = frozenset(zero_offsets)
        by_id = dict(zip(ids, self._measures))
        for measure_id in sorted(self._zero_offsets):
            if measure_id not in by_id:
                raise ValueError(
                    f"Measure {measure_id!r} is stated at offset 0, but no measure of "
                    "the map has that ID"
                )
            if isinstance(by_id[measure_id], MeasureConstituent):
                raise ValueError(
                    f"Measure {measure_id!r} is stated at offset 0, but it is a "
                    "MeasureConstituent, whose offset is above 0"
                )
        self._name = name
        self._meta = dict(meta) if meta else {}
        if id is not None:
            self._id = validate_id(id)
        else:
            minter = (
                IdMinter(seed)
                if seed is not None
                else content_minter(
                    MEASURE_MAP_PREFIX,
                    name,
                    [repr(measure) for measure in self._measures],
                )
            )
            self._id = minter.mint(MEASURE_MAP_PREFIX)

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, MeasureMap):
            return NotImplemented
        return (
            len(self) == len(other)
            and all(
                type(left) is type(right) and left == right
                for left, right in zip(self, other, strict=True)
            )
            and all(
                (left.id in self._zero_offsets) == (right.id in other._zero_offsets)
                for left, right in zip(self, other, strict=True)
            )
        )

    def __repr__(self) -> str:
        total = self.total_actual_length
        length = "abstract" if total is None else str(total)
        signatures = tuple(
            dict.fromkeys(
                measure.time_signature
                for measure in self._measures
                if measure.time_signature is not None
            )
        )
        return (
            f"MeasureMap(measures={len(self)}, actual_length={length}, "
            f"signatures={signatures!r})"
        )

    def __iter__(self) -> Iterator[Measure]:
        return iter(self._measures)

    def __len__(self) -> int:
        return len(self._measures)

    def __getitem__(self, index: int | slice) -> Measure | tuple[Measure, ...]:
        return self._measures[index]

    @property
    def measures(self) -> tuple[Measure, ...]:
        """Measures in printed order."""
        return self._measures

    @property
    def id(self) -> str:  # noqa: A003 - the manifest's key
        """The map's id in a manifest."""
        return self._id

    @property
    def name(self) -> str | None:
        """The map's display name, or None."""
        return self._name

    @property
    def meta(self) -> dict[str, Any]:
        """The map's free metadata."""
        return dict(self._meta)

    @property
    def total_actual_length(self) -> Fraction | None:
        """Sum of actual lengths, or ``None`` when any length is abstract."""
        if any(measure.actual_length is None for measure in self._measures):
            return None
        return sum(
            (
                measure.actual_length
                for measure in self._measures
                if measure.actual_length is not None
            ),
            Fraction(0),
        )

    def by_id(self, measure_id: str) -> Measure:
        """Return the uniquely identified measure.

        Args:
            measure_id: Identifier to locate.

        Returns:
            The measure with that identifier.

        Raises:
            KeyError: If no measure has the requested identifier.
        """
        for measure in self._measures:
            if measure.id == measure_id:
                return measure
        raise KeyError(measure_id)

    def stated_offset(self, measure_id: str) -> Fraction | None:
        """Return the offset within its bar that the measure's source states.

        Args:
            measure_id: The measure's ID.

        Returns:
            A :class:`MeasureConstituent`'s offset, 0 for a measure whose
            source states an offset of 0, and ``None`` where the source states
            none (an upbeat of a Humdrum, MEI or MusicXML file, a row without
            ``offset_within_measure``).

        Raises:
            KeyError: If no measure has the ID.

        Examples:
            >>> bars = MeasureMap.from_rows(
            ...     [{"count": 1, "time_signature": "4/4", "actual_length": 1}, {"count": 2}]
            ... )
            >>> bars.stated_offset("1") is None
            True
            >>> MeasureMap(bars, zero_offsets={"1"}).stated_offset("1")
            Fraction(0, 1)
        """
        return self._stated_offset(self.by_id(measure_id))

    def _stated_offset(self, measure: Measure) -> Fraction | None:
        """Return the offset the source of *measure*, one of the map's, states."""
        if isinstance(measure, MeasureConstituent):
            return measure.offset_within_measure
        return Fraction(0) if measure.id in self._zero_offsets else None

    def get_slice(
        self, start: Fraction | int, end: Fraction | int, *, seed: int | None = None
    ) -> MeasureMap:
        """Return the measures holding ``[start, end)``, re-based to *start*.

        Positions are quarters, as the map's ``qstamp`` values. A measure is
        kept when it overlaps the range (``qstamp < end`` and ``qstamp +
        actual_length > start``); it keeps its ``id``, ``number``, ``name``,
        ``time_signature``, ``nominal_length``, repeat marks, ``volta`` and
        the row keys it was read with, and a stated offset of 0 where it is
        not cut. Its ``actual_length`` becomes the part
        inside the range, a part cut off at the start adds to its
        ``offset_within_measure``, and ``next`` keeps only the measures the
        slice holds. Each measure is classified again by
        :meth:`Measure.from_values`, so a measure cut at its start becomes a
        :class:`MeasureConstituent`. Counts and qstamps follow from the
        slice's own printed order; the slice is a new, unnamed map with a
        minted id.

        Args:
            start: The first position of the range, in quarters.
            end: The position the range ends before, in quarters.
            seed: The seed of the minter of the slice's id; without one, it
                is minted from the slice's content. Not stored.

        Returns:
            The measure map of the range.

        Raises:
            ValueError: If a measure states no ``qstamp`` or no
                ``actual_length`` (an abstract map has no positions to
                slice), *start* is not before *end*, the range leaves
                ``[0, total_actual_length]``, or a measure cut at its start
                cannot lie at an offset (a cadenza, or a measure without
                nominal length).

        Examples:
            >>> bars = MeasureMap.from_rows(
            ...     [{"count": 1, "time_signature": "3/4"}, {"count": 4}]
            ... )
            >>> part = bars.get_slice(3, 9)
            >>> [measure.id for measure in part], part[0].qstamp
            (['2', '3'], Fraction(0, 1))
        """
        start, end = Fraction(start), Fraction(end)
        if any(
            measure.qstamp is None or measure.actual_length is None
            for measure in self._measures
        ):
            raise ValueError(
                "Cannot slice an abstract MeasureMap: every measure must state "
                "its qstamp and actual_length"
            )
        total = self.total_actual_length
        if start >= end:
            raise ValueError(
                f"A measure map slice must start before it ends, not at {start} "
                f"and {end}"
            )
        if start < 0 or total is None or end > total:
            raise ValueError(
                f"The slice [{start}, {end}) leaves the measure map, which spans "
                f"[0, {total}]"
            )
        held: list[tuple[Measure, Fraction, Fraction]] = []
        for measure in self._measures:
            qstamp, length = measure.qstamp, measure.actual_length
            assert qstamp is not None and length is not None
            if qstamp < end and qstamp + length > start:
                held.append((measure, qstamp, qstamp + length))
        ids = {measure.id for measure, _, _ in held}
        sliced = type(self)(
            (
                Measure.from_values(
                    id=measure.id,
                    qstamp=max(first, start) - start,
                    number=measure.number,
                    name=measure.name,
                    time_signature=measure.time_signature,
                    nominal_length=measure.nominal_length,
                    actual_length=min(last, end) - max(first, start),
                    start_repeat=measure.start_repeat,
                    end_repeat=measure.end_repeat,
                    next=tuple(
                        successor
                        for successor in measure.next or ()
                        if successor in ids
                    ),
                    volta=measure.volta,
                    offset_within_measure=(
                        getattr(measure, "offset_within_measure", Fraction(0))
                        + max(start - first, Fraction(0))
                    ),
                )
                for measure, first, last in held
            ),
            seed=seed,
            zero_offsets=[
                measure.id
                for measure, first, _ in held
                if measure.id in self._zero_offsets and first >= start
            ],
        )
        sliced._unknown_row_keys = {
            measure_id: keys
            for measure_id, keys in self._unknown_row_keys.items()
            if measure_id in ids
        }
        return sliced

    def with_anacrusis_offsets(self, *, seed: int | None = None) -> MeasureMap:
        """Return the map with the anacrusis offset floating measures infer.

        A measure map holds the offsets its source states. Floating measures
        read an opening measure that states none by their own convention:
        a first measure shorter than its nominal length, stating no offset
        and not the first part of a split bar, is an anacrusis, the closing
        part of nominal bar 0 at offset ``nominal_length - actual_length``
        (see :meth:`QuartersToFloatingMeasures.from_measure_map
        <timetoalign.maps.interval.QuartersToFloatingMeasures.from_measure_map>`).
        This standardisation writes that offset into the first measure of a
        new map, which becomes a :class:`MeasureConstituent`; every other
        measure, the row keys read with them, the stated offsets of 0, the
        name and ``meta`` are kept. ``meta["changes"]`` is where
        standardisation records what it changes: the new map lists there,
        after any change the map already records, one line naming the
        measure and the inferred offset as ``nominal_length -
        actual_length``. Its floating measures read as the original's.

        Args:
            seed: The seed of the minter of the new map's id; without one, it
                is minted from the new map's content. Not stored.

        Returns:
            The map with the inferred offset, or this map itself when the
            convention infers none (a stated offset, 0 included, a thetic
            opening, a split first bar).

        Examples:
            >>> bars = MeasureMap.from_rows(
            ...     [
            ...         {"count": 1, "time_signature": "4/4", "actual_length": 1},
            ...         {"count": 2, "actual_length": 4},
            ...     ]
            ... )
            >>> standard = bars.with_anacrusis_offsets()
            >>> standard[0].offset_within_measure, standard.meta["changes"]
            (Fraction(3, 1), ["measure '1': offset_within_measure 3 inferred as nominal_length 4 - actual_length 1"])
        """
        from timetoalign.maps.interval import QuartersToFloatingMeasures

        first = QuartersToFloatingMeasures._anacrusis_record(self)
        if first is None:
            return self
        changes = list(self._meta.get("changes") or ())
        changes.append(
            f"measure {first.id!r}: offset_within_measure {first.offset_within_measure} "
            f"inferred as nominal_length {first.nominal_length} - actual_length "
            f"{first.actual_length}"
        )
        standard = type(self)(
            (first, *self._measures[1:]),
            name=self._name,
            meta={**self._meta, "changes": changes},
            seed=seed,
            zero_offsets=self._zero_offsets,
        )
        standard._unknown_row_keys = self._unknown_row_keys
        return standard

    def to_rows(self, *, compress: bool = True) -> list[dict[str, Any]]:
        """Return Measure Map rows, omitting entries equal to their default successor.

        A row holds every value its measure states, ``number`` (and ``name``)
        falling back to the count where a measure states none: ``ID`` only when
        it is not ``str(count)``, ``next`` as row IDs (on the last row only when it names
        a successor), ``volta`` when set (a number, or a list where the
        measure states several), and ``offset_within_measure`` where the
        measure states an offset, 0 included (:meth:`stated_offset`), and
        ``null`` where it states none after a measure stating 0; then the
        keys outside the row form that the measure's row was read with. The
        first and the last rows are always retained, and so is every row read
        with such keys. Every other row is omitted when it equals the default
        successor of the preceding measure: count increments, the ID is
        ``str(count)``, qstamp advances by actual_length, actual_length
        becomes nominal_length, number increments, name becomes that number,
        signatures and nominal lengths persist, repeats clear, ``volta`` is
        unset, ``offset_within_measure`` stays 0 where the preceding measure
        states 0 and is unset otherwise, and ``next`` names the following
        measure. A run of measures stating 0 is thus written as its first
        row, as a run stating none is.

        Args:
            compress: Whether to omit default-successor rows.

        Returns:
            JSON-safe compressed or full Measure Map rows.

        Raises:
            ValueError: If the map holds a ``SplitRegularMeasure`` or
                ``SplitIrregularMeasure``, which no row can express; nothing
                is returned.
        """
        measures = self._measures
        for measure in measures:
            if isinstance(measure, (SplitRegularMeasure, SplitIrregularMeasure)):
                raise ValueError(
                    f"Measure {measure.id!r} is a {type(measure).__name__}, which "
                    "the Measure Map row form cannot express"
                )
        last = len(measures) - 1

        def encoded(values: dict[str, Any]) -> dict[str, Any]:
            """Return the row's set keys in row order, quarter values as JSON numbers."""
            return {
                key: (
                    number_to_json(values[key]) if key in _QUARTER_KEYS else values[key]
                )
                for key in _ROW_KEYS
                if values.get(key) is not None
            }

        def row_for(index: int) -> dict[str, Any]:
            """Return the Measure Map row of the measure at *index*."""
            measure = measures[index]
            number = measure.number if measure.number is not None else measure.count
            successors = list(measure.next or ())
            offset = self._stated_offset(measure)
            row = encoded(
                {
                    "ID": None if measure.id == str(measure.count) else measure.id,
                    "count": measure.count,
                    "qstamp": measure.qstamp,
                    "number": number,
                    "name": measure.name if measure.name is not None else str(number),
                    "time_signature": measure.time_signature,
                    "nominal_length": measure.nominal_length,
                    "actual_length": measure.actual_length,
                    "start_repeat": measure.start_repeat,
                    "end_repeat": measure.end_repeat,
                    "next": successors if index < last or successors else None,
                    "volta": (
                        list(measure.volta)
                        if isinstance(measure.volta, tuple)
                        else measure.volta
                    ),
                    "offset_within_measure": offset,
                }
            )
            if (
                offset is None
                and index > 0
                and _successor_offset(self._stated_offset(measures[index - 1]))
                is not None
            ):
                row["offset_within_measure"] = None
            return row

        def default_successor(index: int) -> dict[str, Any]:
            """Return the default successor row of the measure at *index*."""
            measure = measures[index]
            successor = row_for(index)
            for key in ("ID", "volta", "offset_within_measure"):
                successor.pop(key, None)
            inherited = _successor_offset(self._stated_offset(measure))
            if inherited is not None:
                successor["offset_within_measure"] = number_to_json(inherited)
            if measure.count is not None:
                successor["count"] = measure.count + 1
            if measure.qstamp is not None and measure.actual_length is not None:
                successor["qstamp"] = number_to_json(
                    measure.qstamp + measure.actual_length
                )
            if measure.actual_length is not None:
                successor.pop("actual_length")
                if measure.nominal_length is not None:
                    successor["actual_length"] = number_to_json(measure.nominal_length)
            if measure.number is not None:
                successor["number"] = measure.number + 1
            if measure.name is not None and measure.number is not None:
                successor["name"] = str(measure.number + 1)
            successor["start_repeat"] = False
            successor["end_repeat"] = False
            successor["next"] = [measures[index + 2].id]
            return successor

        unknown = self._unknown_row_keys

        def unknown_keys(measure_id: str | None) -> Mapping[str, Any]:
            """Return the keys kept for the measure *measure_id* beyond the row's."""
            return {} if measure_id is None else unknown.get(measure_id, {})

        return [
            {**row_for(index), **deepcopy(dict(unknown_keys(measures[index].id)))}
            for index in range(len(measures))
            if not compress
            or index in (0, last)
            or measures[index].id in unknown
            or row_for(index) != default_successor(index - 1)
        ]

    def to_dict(self, *, minimal: bool = True) -> dict[str, Any]:
        """Return this map as its ``measure_maps`` entry.

        Args:
            minimal: Write the minimal form (the default): ``name`` and
                ``meta`` left out at their defaults. With False, the complete
                form: both written, their defaults included.

        Returns:
            ``{"id", "name", "meta", "rows"}``, the rows compressed, then the
            entry's unknown keys kept when it was read.
        """
        return self._dict_form(
            {
                "id": self._id,
                "name": self._name,
                "meta": deepcopy(dict(self._meta)),
                "rows": self.to_rows(),
            },
            minimal=minimal,
        )
