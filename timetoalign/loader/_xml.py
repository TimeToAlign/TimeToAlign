"""Names shared by the loaders that read XML."""

from __future__ import annotations

from collections import Counter
from typing import Any

from timetoalign.loader.base import Locator, locate

XML_ID = "{http://www.w3.org/XML/1998/namespace}id"
"""The ``xml:id`` attribute as :mod:`xml.etree.ElementTree` names it."""


#: One step of an element's place in its document: its local name and its
#: position among its parent's children of that name, from 1.
ElementStep = tuple[str, int]


def element_steps(root: Any) -> dict[Any, tuple[ElementStep, ...]]:
    """The place of every element of the tree *root* as locator steps, keyed by the element.

    One step per element from the root down to the element: its local name
    and its position among its parent's children of the same name, from 1
    (the root's ``1``), so that ``/ieee1599/logic/los/part[2]`` is
    ``ieee1599=1, logic=1, los=1, part=2``; namespaces are left out, a
    comment or a processing instruction is named ``comment()``. One walk
    over the tree, for an :mod:`xml.etree.ElementTree` tree and an lxml one
    alike: the mapping holds every element, so lxml gives back the same
    element object for each while it is held.
    """
    steps: dict[Any, tuple[ElementStep, ...]] = {}

    def walk(element: Any, place: tuple[ElementStep, ...]) -> None:
        steps[element] = place
        seen: Counter[str] = Counter()
        for child in element:
            name = _local(child.tag)
            seen[name] += 1
            walk(child, (*place, (name, seen[name])))

    walk(root, ((_local(root.tag), 1),))
    return steps


def element_locator(
    steps: tuple[ElementStep, ...], element: Any, keys: tuple[str, ...] = (XML_ID,)
) -> Locator:
    """The locator of *element*, whose place is *steps* (:func:`element_steps`).

    Its steps, then the first of the attributes *keys* the element states
    (not empty) as one more step, named after the attribute: ``xml:id``
    for :data:`XML_ID`, the attribute's own name otherwise
    (:func:`~timetoalign.loader.base.locate`).
    """
    for attribute in keys:
        value = element.get(attribute)
        if value:
            name = "xml:id" if attribute == XML_ID else attribute
            return locate(*steps, key=value, key_name=name)
    return locate(*steps)


def _local(tag: object) -> str:
    """An element's tag without its namespace (a comment's: its kind)."""
    return tag.rpartition("}")[2] if isinstance(tag, str) else "comment()"
