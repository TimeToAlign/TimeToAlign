"""The keys a loader's rows state: a column only where its source states it."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from typing import Any


def stated_keys(
    rows: Sequence[Mapping[str, Any]], keys: Iterable[str] | None = None
) -> list[str]:
    """The keys for which some row of *rows* states a value.

    A loader builds its rows with every key it may read, and a column is kept
    only where the source states it: a score without quarter tones gets no
    ``cents`` column, a document without lyrics no ``text`` column. A row
    states a value for a key where it holds the key and the value is not
    ``None``.

    Args:
        rows: Row dicts.
        keys: The keys to look at, in the order they are returned; by default
            the first row's keys.

    Returns:
        Those of *keys* that hold a value in at least one row, in order;
        empty where *rows* is empty.

    Examples:
        >>> stated_keys([{"id": "n1", "cents": None}, {"id": "n2", "cents": None}])
        ['id']
        >>> stated_keys([{"cents": None}, {"cents": 50.0}], ("cents",))
        ['cents']
    """
    if not rows:
        return []
    candidates = rows[0].keys() if keys is None else keys
    return [key for key in candidates if any(row.get(key) is not None for row in rows)]
