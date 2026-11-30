"""Pair the notes of two encodings of one theme: a common subsequence and a theme matcher.

:class:`~timetoalign.loader.alignment.MtdLoader` joins the notes of a
theme's MIDI files with these two procedures.

:func:`common_subsequence` pairs two note lists element by element: the
index pairs of a longest common subsequence of two sequences of keys.

:func:`match_theme` locates a theme (a melody: notes with an onset in
quarters and a MIDI pitch) in a table of notes, tolerating encoding
errors. The search is a local alignment over the table's onsets:

- a theme note may match any note sounding at an onset, so the melody may
  lie in an inner voice or pass from one staff to another;
- pitch is compared by intervals, so a transposition costs nothing, and an
  interval off by one or two semitones costs less than a wrong one;
- rhythm is compared by the distance between consecutive onsets, under one
  scale per hit (1, or 2 and 1/2 for encodings that halve or double the
  note values), with a tolerance for misread durations;
- a theme note the table lacks is skipped at a cost; notes between two
  matched onsets (an accompaniment, ornaments) are free.

A hit's score is the sum of its steps divided by the best score the theme
could reach, so 1.0 is a perfect match and the threshold reads as a share.
The search stops at the first hit, the earliest in the table whose score
reaches the threshold.
"""

from __future__ import annotations

import math
from collections.abc import Hashable, Sequence
from dataclasses import dataclass, field

import pandas as pd

#: Score of a theme step whose interval and rhythm agree exactly.
MATCH = 2.0
#: Score of an interval off by one or two semitones.
NEAR = 0.5
#: Score of any other interval.
WRONG = -1.0
#: Cost of a theme note the table lacks.
SKIP = -1.5
#: Relative tolerance on the distance between two onsets.
RHYTHM_TOLERANCE = 0.34
#: Weight of a rhythm deviation (in octaves of the duration ratio).
RHYTHM_WEIGHT = 1.0
#: Scales tried between theme quarters and table quarters.
SCALES = (1.0, 0.5, 2.0)
#: The least share of the best possible score a hit needs.
THRESHOLD = 0.6

_State = tuple[int, int, int]
_Melody = list[tuple[Hashable, float, int]]
_Onsets = list[tuple[float, list[tuple[Hashable, int]]]]


def common_subsequence(
    a: Sequence[Hashable], b: Sequence[Hashable]
) -> list[tuple[int, int]]:
    """The index pairs of a longest common subsequence of *a* and *b*.

    Of several longest ones, the one taking the earliest elements of *a*.
    """
    lengths = [[0] * (len(b) + 1) for _ in range(len(a) + 1)]
    for i in range(len(a) - 1, -1, -1):
        for j in range(len(b) - 1, -1, -1):
            lengths[i][j] = (
                lengths[i + 1][j + 1] + 1
                if a[i] == b[j]
                else max(lengths[i + 1][j], lengths[i][j + 1])
            )
    pairs: list[tuple[int, int]] = []
    i, j = 0, 0
    while i < len(a) and j < len(b):
        if a[i] == b[j] and lengths[i][j] == lengths[i + 1][j + 1] + 1:
            pairs.append((i, j))
            i, j = i + 1, j + 1
        elif lengths[i + 1][j] >= lengths[i][j + 1]:
            i += 1
        else:
            j += 1
    return pairs


@dataclass(frozen=True)
class Hit:
    """One place where the theme was found.

    Attributes:
        score: The hit's share of the best possible score, at most 1.0.
        scale: Table quarters per theme quarter.
        pairs: ``(theme row, table row)`` for each matched theme note, by
            the index labels of the two tables.
    """

    score: float
    scale: float
    pairs: tuple[tuple[Hashable, Hashable], ...] = field(repr=False)

    @property
    def first(self) -> Hashable:
        """The table row matched to the hit's first theme note."""
        return self.pairs[0][1]

    @property
    def last(self) -> Hashable:
        """The table row matched to its last theme note."""
        return self.pairs[-1][1]


def _melody(theme: pd.DataFrame) -> _Melody:
    """The theme's notes in order, the highest note of each onset."""
    ordered = theme.sort_values(["onset", "pitch"], ascending=[True, False])
    rows = ordered.drop_duplicates("onset", keep="first")
    return [
        (idx, float(row["onset"]), int(row["pitch"])) for idx, row in rows.iterrows()
    ]


def _onsets(notes: pd.DataFrame) -> _Onsets:
    """The table's onsets in order, each with its notes."""
    groups: dict[float, list[tuple[Hashable, int]]] = {}
    for idx, row in notes.iterrows():
        if bool(pd.isna(row["pitch"])) or bool(pd.isna(row["onset"])):
            continue
        groups.setdefault(float(row["onset"]), []).append((idx, int(row["pitch"])))
    return sorted(groups.items())


def _interval_score(found: int, expected: int) -> float:
    off = abs(found - expected)
    if off == 0:
        return MATCH
    if off <= 2:
        return NEAR
    return WRONG


def _rhythm_cost(found: float, expected: float) -> float | None:
    """Cost of a distance between onsets, or None if out of tolerance."""
    if found <= 0 or expected <= 0:
        return None
    if abs(found - expected) > RHYTHM_TOLERANCE * expected:
        return None
    return RHYTHM_WEIGHT * abs(math.log2(found / expected))


def _search(
    melody: _Melody, onsets: _Onsets, scale: float, horizon: float = math.inf
) -> list[Hit]:
    """Align the melody under one scale up to its first hit; stop beyond *horizon*."""
    n = len(melody)
    best = MATCH * (n - 1)
    times = [t for t, _ in onsets]
    onset_of = {row: j for j, (_, notes) in enumerate(onsets) for row, _ in notes}
    longest = max(b[1] - a[1] for a, b in zip(melody, melody[1:]))
    # state[(i, j, k)] = (score, back pointer): theme note i on note k of onset j
    state: dict[_State, tuple[float, _State | None]] = {}
    by_onset: dict[int, set[_State]] = {}
    hits: list[Hit] = []

    def offer(key: _State, value: float, back: _State | None) -> None:
        if state.get(key, (-math.inf, None))[0] < value:
            state[key] = (value, back)
            by_onset.setdefault(key[1], set()).add(key)

    def trace(end: _State) -> tuple[tuple[Hashable, Hashable], ...]:
        pairs: list[tuple[Hashable, Hashable]] = []
        node: _State | None = end
        while node is not None:
            i, j, k = node
            pairs.append((melody[i][0], onsets[j][1][k][0]))
            node = state[node][1]
        return tuple(reversed(pairs))

    def first_of(found: list[Hit]) -> list[Hit]:
        first = {row for _, row in found[0].pairs}
        same = [h for h in found if first & {row for _, row in h.pairs}]
        return [max(same, key=lambda h: h.score)]

    for j, (t, notes) in enumerate(onsets):
        if t > horizon:
            break
        for k in range(len(notes)):
            # a hit may begin with the theme's first or second note
            for i in (0, 1):
                if i < n:
                    offer((i, j, k), SKIP * i, None)
        # extend every state ending at onset j to the later onsets it can reach
        for i, _, k in sorted(by_onset.get(j, ())):
            value = state[(i, j, k)][0]
            pitch_here = onsets[j][1][k][1]
            for step in (1, 2):
                ni = i + step
                if ni >= n:
                    break
                expected = scale * (melody[ni][1] - melody[i][1])
                skipped = SKIP * (step - 1)
                limit = t + expected * (1 + RHYTHM_TOLERANCE)
                nj = j + 1
                while nj < len(onsets) and times[nj] <= limit:
                    cost = _rhythm_cost(times[nj] - t, expected)
                    if cost is not None:
                        for nk, (_, p) in enumerate(onsets[nj][1]):
                            gain = _interval_score(
                                p - pitch_here, melody[ni][2] - melody[i][2]
                            )
                            offer(
                                (ni, nj, nk), value + skipped + gain - cost, (i, j, k)
                            )
                    nj += 1
        # a hit ends with the theme's last or second-to-last note
        for k in range(len(notes)):
            for i, tail in ((n - 1, 0.0), (n - 2, SKIP)):
                if (i, j, k) in state and i > 0 and state[(i, j, k)][1] is not None:
                    share = (state[(i, j, k)][0] + tail) / best
                    if share >= THRESHOLD:
                        hits.append(Hit(round(share, 4), scale, trace((i, j, k))))
        if hits:
            # let the first hit finish: a later ending of the same hit may
            # score higher, so stop once no step from its end can still land
            settled = times[onset_of[hits[0].last]] + scale * longest * (
                1 + RHYTHM_TOLERANCE
            )
            if j + 1 == len(onsets) or times[j + 1] > settled:
                return first_of(hits)
    return first_of(hits) if hits else []


def match_theme(theme: pd.DataFrame, notes: pd.DataFrame) -> Hit | None:
    """Find the theme in the table's notes: its first hit, or None.

    Args:
        theme: The theme's notes, one row each, columns ``onset`` (quarters)
            and ``pitch`` (MIDI pitch), indexed by the labels a hit's pairs
            name.
        notes: The table's notes, the same columns, onsets in quarters from
            its start.

    Returns:
        The earliest hit in the table whose score reaches :data:`THRESHOLD`,
        the best of the :data:`SCALES` that reach it first; None if there is
        none, or if the theme has fewer than two onsets (no step to compare).
    """
    melody = _melody(theme)
    if len(melody) < 2:
        return None
    onsets = _onsets(notes)
    found: list[Hit] = []
    start_of = {row: t for t, rows in onsets for row, _ in rows}
    span = melody[-1][1] - melody[0][1]
    for scale in SCALES:
        horizon = math.inf
        if found:
            # a later hit under this scale cannot begin before the earliest one
            horizon = min(start_of[h.first] for h in found) + scale * span * (
                1 + RHYTHM_TOLERANCE
            )
        found.extend(_search(melody, onsets, scale, horizon))
    if not found:
        return None
    earliest = min(start_of[h.first] for h in found)
    return max(
        (h for h in found if start_of[h.first] == earliest), key=lambda h: h.score
    )
