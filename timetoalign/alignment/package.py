"""An AlignmentBundle as a dictionary, as a manifest with its files, and in a package.

The bundle's manifest dictionary (:meth:`AlignmentBundle.to_dict`,
:meth:`AlignmentBundle.from_dict`), the tables written beside it, the merge
of several bundles into one (:meth:`AlignmentBundle.from_bundles`) and the
resources such a merge names; and :class:`Package`, a folder of manifests
sharing their tables, which ``package.yaml`` lists.
"""

from __future__ import annotations

import copy
import hashlib
import itertools
import math
import os
import posixpath
import shutil
import tempfile
import weakref
from collections.abc import (
    Callable,
    Collection,
    Iterable,
    Iterator,
    Mapping,
    Sequence,
)
from dataclasses import dataclass
from dataclasses import field as dataclass_field
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal
from urllib.parse import quote, unquote, urlsplit
from urllib.request import url2pathname

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq
import timetoshare
from timetoshare import loads
from timetoshare.tables import (
    ELEMENT_KINDS,
    MATCH_CLAIM_SCHEMA,
    NON_EVENT_KINDS,
    PACKAGE_FILE,
    PARSE_SCHEMA,
    REGISTRY_SCHEMA,
    TYPE_METADATA_KEY,
    VERSION_METADATA_KEY,
    RegistryWriter,
    check_parses,
    check_registry,
    is_table_resource,
    package_problems,
    read_table,
)
from timetoshare.tables import resolve as timetoshare_resolve
from timetoshare.tables import (
    table_files,
    write_non_event_rows,
)
from timetoshare.tables.package import non_event_rows_of, table_non_event_rows
from timetoshare.validation.diagnostics import axes_by_id, manifest_ids

from timetoalign.alignment.claim_store import _refuse_shared_claim_ids
from timetoalign.alignment.claims import MatchClaimField, _belonging, _flat_nodes
from timetoalign.core import NumberType, TimeUnit
from timetoalign.core.fields import _filled
from timetoalign.core.ids import (
    IdMinter,
    _HashSink,
    _refuse_held_ids,
    _stream_into,
    quote_id,
    seed_from,
)
from timetoalign.storage.registry import Parse, _without_run_columns, parse_table
from timetoalign.timelines import TimelineGroup
from timetoalign.timelines.manifest import (
    _NEW_FILE,
    _ROW_GROUP_SIZE,
    ALWAYS_WRITTEN_KINDS,
    PARQUET_MEDIA_TYPE,
    TABLES_FOLDER,
    EventTables,
    Integrity,
    Manifest,
    Resource,
    _timeline_ids,
    _validated_by_the_file,
    _write_package_file,
    content_in_memory,
    distinct_strings,
    event_tables,
    joined_column,
    joined_parts,
    joined_schema,
    non_event_table,
    pre_parsed_schema,
    registry_rows_in_memory,
    resource_path,
    table_url,
)
from timetoalign.timelines.skeleton import _warn

if TYPE_CHECKING:
    from timetoalign.alignment.bundle import AlignmentBundle


def _merged_resources(
    bundles: Sequence["AlignmentBundle"], merged: "AlignmentBundle"
) -> list[Resource]:
    """The resources a merge of *bundles* into *merged* names, every id kept.

    Every source's resources are carried as they stand, in source order,
    with one exception: the merge holds one table of each type (its
    MatchClaim table holds every source's MatchClaims, its registry the
    events that travel with the timelines), and the library writes a
    bundle's rows of a table type into one table, at the first entry of
    that type (:func:`_write_tables`). So the first entry of a type, in
    source order, names the merged table, and every later entry of that
    type, of the same source or of a later one, is not carried.
    :meth:`AlignmentBundle.to_file` writes the merged table at that entry's
    URL under its ID. A table a source carries as it stands (of a type the
    bundle does not read) is carried like any other resource.

    Raises:
        ValueError: If the id of a resource carried is held in the merge
            already, by a resource of another source, an element of a
            source's timeline trees, a source's group or *merged* itself,
            naming the id and both holders, before anything is merged.
    """
    carried: list[tuple[AlignmentBundle, Resource]] = []
    table_types: set[str] = set()
    for bundle in bundles:
        for resource in bundle.resources:
            if resource.is_table and resource.id not in bundle._carried_tables:
                if resource.type in table_types:
                    continue
                table_types.add(resource.type)
            carried.append((bundle, resource))
    if not carried:
        return []
    taken: dict[str, str] = {}
    for bundle in bundles:
        # Every ID of the bundle's trees and groups; the bundle's own ID is
        # not carried into the merge.
        itself = f"bundle {quote_id(bundle.id)}"
        for held_id, holder in bundle._scope_ids().items():
            if held_id != bundle.id or holder != itself:
                taken.setdefault(held_id, holder)
    taken.setdefault(merged.id, f"bundle {quote_id(merged.id)}")
    _refuse_held_ids(
        [
            (
                resource.id,
                f"resource {quote_id(resource.id)} of bundle {quote_id(bundle.id)}",
            )
            for bundle, resource in carried
        ],
        taken,
        scope=f"bundle {quote_id(merged.id)}",
    )
    return [resource for _, resource in carried]


def _from_dict(cls: type[AlignmentBundle], data: dict[str, Any]) -> "AlignmentBundle":
    """Implement :meth:`AlignmentBundle.from_dict`."""
    manifest, content = Manifest.read(data)
    bundle = cls(
        id=manifest.id or "",
        name=manifest.name,
        meta=manifest.meta,
        styling=manifest.styling,
        resources=manifest.resources,
    )
    bundle._unknown_keys = manifest._unknown_keys
    bundle._has_graphical = manifest.has_graphical
    bundle._band_orders = manifest.band_orders
    bundle._measure_maps = manifest.measure_maps
    bundle._set_statement_state(manifest.statement_state, manifest.prefixes)
    for group_data in content.groups:
        group = TimelineGroup._from_group_object(
            group_data, content.timelines, content.order.get(group_data["id"])
        )
        bundle.add_group(group)
    # Manifest.read found every id of the manifest unique, the groups'
    # included, and a group read holds its given id: admitting a root
    # (``add_timeline``) would rename nothing and refuse nothing, at the
    # cost of a pass over the bundle's trees per root.
    for root in content.roots:
        if bundle.timelines.get(root.id) is not root:
            bundle._register(root)
    return bundle


def _from_bundles(
    cls: type[AlignmentBundle],
    bundles: list["AlignmentBundle"],
    *,
    id: str = "",
    name: str | None = None,
    seed: int | None = None,
) -> "AlignmentBundle":
    """Implement :meth:`AlignmentBundle.from_bundles`."""
    _refuse_shared_claim_ids(bundles)
    merged = cls(id=id, name=name, seed=seed)
    merged.resources = _merged_resources(bundles, merged)
    merged._carried_tables = {
        resource_id: path
        for bundle in bundles
        for resource_id, path in bundle._carried_tables.items()
    }
    merged._shared_tables = frozenset().union(
        *(bundle._shared_tables for bundle in bundles)
    ) & {resource.id for resource in merged.resources}
    read_through = [
        bundle._package_registries
        for bundle in bundles
        if bundle._package_registries is not None
    ]
    merged._package_registries = (
        tuple(dict.fromkeys(path for paths in read_through for path in paths))
        if read_through
        else None
    )
    for bundle in bundles:
        for group in bundle.groups.values():
            rebuilt = TimelineGroup(
                id=group.id,
                name=group.name,
                meta=group.meta,
            )
            # A member keeps its own lock: merging locks nothing.
            for member in group:
                rebuilt._admit_member(member)
            merged._take_group(rebuilt)
        grouped = bundle.timeline_to_groups
        for timeline_id, timeline in bundle.timelines.items():
            if timeline_id in grouped:
                continue
            if merged.timelines.get(timeline.id) is timeline:
                continue
            merged.add_timeline(timeline)
        merged._take_claims_of(bundle)
    return merged


#: The table types a bundle reads into its timelines and writes from them;
#: a table resource of any other type is carried as it stands.
_READ_TYPES = ("Registry", "MatchClaim")

#: The table types the format defines, which are no pre-parsed table.
_OWN_TYPES = ("Registry", "Parse", "MatchClaim")


def _package_root(
    manifest: Path, data: Mapping[str, Any] | None = None
) -> tuple[Path, bool]:
    """The root of the package the manifest file *manifest* lies in, and
    whether a ``package.yaml`` lists it: the nearest folder above it whose
    ``package.yaml`` lists it, else the nearest folder holding the manifest
    and every file or folder its table resources name (a manifest alone:
    its own folder where its tables lie beside it). *data* is the
    manifest's value, read from the file where not given."""
    resolved = manifest.resolve()
    for folder in resolved.parents:
        listing = folder / PACKAGE_FILE
        if not listing.is_file():
            continue
        try:
            document = loads(listing.read_text(encoding="utf-8"))
        except ValueError:
            continue
        for entry in document.get("manifests") or ():
            url = entry.get("url") if isinstance(entry, Mapping) else None
            if not isinstance(url, str):
                continue
            try:
                listed = resource_path(folder, url)
            except ValueError:
                continue
            if listed.resolve() == resolved:
                return folder, True
    return _lone_root(resolved, data), False


def _lone_root(manifest: Path, data: Mapping[str, Any] | None) -> Path:
    """The root of the manifest file *manifest* (resolved) that no
    ``package.yaml`` lists: the nearest folder holding it and every file or
    folder its table resources name by a relative URL. A URL with a scheme,
    a host, a query or a path from ``/`` names a table outside, and moves
    the root nowhere; a fragment is no part of the path."""
    if data is None:
        try:
            data = loads(manifest.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return manifest.parent
    held = [manifest.parent]
    resources = data.get("resources") if isinstance(data, Mapping) else None
    for resource in resources if isinstance(resources, list) else ():
        if not isinstance(resource, Mapping) or not isinstance(
            resource.get("url"), str
        ):
            continue
        if not isinstance(resource.get("type"), str) or not is_table_resource(resource):
            continue
        parts = urlsplit(resource["url"])
        if (
            parts.scheme
            or parts.netloc
            or parts.query
            or not parts.path
            or parts.path.startswith("/")
        ):
            continue
        held.append(Path(os.path.normpath(manifest.parent / unquote(parts.path))))
    return Path(os.path.commonpath(held))


def _location_path(root: Path, location: str) -> Path | None:
    """The path a registry row's *location* names in the package lying at
    *root*, or None for an absolute URI (a resource outside the package)."""
    if urlsplit(location).scheme:
        return None
    return resource_path(root, location)


#: Where local files are published, as :func:`_published_addresses` reads
#: a writer's ``published`` argument: each local path (resolved) with its
#: public URL, the deepest path first.
_Addresses = tuple[tuple[Path, str], ...]


def _published_addresses(
    published: Mapping[str | os.PathLike[str], str] | None,
) -> _Addresses:
    """A writer's *published* argument as the source writer reads it: each
    local folder or file, resolved, with the public URL it is published at,
    the deepest path first, so that a mapping of an archive wins over one of
    the folder holding it.

    Examples:
        >>> addresses = _published_addresses(
        ...     {"/data": "https://a.org/raw", "/data/set.zip": "https://a.org/set.zip"}
        ... )
        >>> [(path.as_posix(), address) for path, address in addresses]
        [('/data/set.zip', 'https://a.org/set.zip'), ('/data', 'https://a.org/raw')]

    Raises:
        ValueError: If an address is not an absolute URL (it has no scheme,
            or is a ``file:`` URL, which names a path of the machine
            writing), naming it.
    """
    addresses: list[tuple[Path, str]] = []
    for local, address in (published or {}).items():
        scheme = urlsplit(address).scheme
        if len(scheme) < 2 or scheme == "file":
            raise ValueError(
                f"published maps {os.fspath(local)!r} to {address!r}, which is no "
                f"public address: a local file is published at an absolute URL "
                f"(https:, ...), never a path or a file: URL; nothing is written."
            )
        addresses.append((Path(local).resolve(), address))
    return tuple(sorted(addresses, key=lambda item: -len(item[0].parts)))


def _reference(path: Path, root: Path, published: _Addresses) -> str:
    """*path* as a source a package lying at *root* names: its public URL
    where *published* maps it (the file itself, or a folder holding it,
    its path from that folder appended), else its path from *root* (a URI
    reference resolved against it) where it lies under it, else its
    ``file:`` URI."""
    absolute = path.resolve()
    for local, address in published:
        if absolute == local:
            return address
        if absolute.is_relative_to(local):
            relative = quote(absolute.relative_to(local).as_posix(), safe="/")
            return f"{address.removesuffix('/')}/{relative}"
    if not absolute.is_relative_to(root.resolve()):
        return absolute.as_uri()
    return quote(absolute.relative_to(root.resolve()).as_posix(), safe="/")


def _file_path(text: str) -> Path | None:
    """The local path a source *text* names (a path, or a ``file:`` URI),
    None for a URI of another scheme."""
    parts = urlsplit(text)
    if parts.scheme and len(parts.scheme) > 1:
        if parts.scheme != "file" or parts.netloc not in ("", "localhost"):
            return None
        return Path(url2pathname(parts.path))
    return Path(text)


def _source_written(
    source: str | None, root: Path, published: _Addresses = ()
) -> str | None:
    """A parse's *source* as a package lying at *root* (a manifest
    alone: its folder) writes it, so that the package names no path of the
    machine that wrote it.

    A file that *published* maps (the file, or a folder holding it) is
    written as its public URL; any other file lying under *root* as its
    path from *root*, a URI reference resolved against it; any other as its
    ``file:`` URI, a path of the machine writing, which the writers warn of
    (:func:`_warn_local_sources`). A member of a
    ZIP archive (``jar:<archive URI>!/<member>``) keeps its member, its
    archive written by the same rule (``jar:<archive URL>!/<member>``). A
    URI of any other scheme is written as it stands. A source as the library
    holds it is a path (absolute, or relative to the current folder) or a
    ``jar:`` URI (:meth:`Parse.of_source <timetoalign.storage.Parse.of_source>`).

    Examples:
        >>> from pathlib import Path
        >>> root = Path("/data/package")
        >>> _source_written("/data/package/scores/a b.mid", root)
        'scores/a%20b.mid'
        >>> _source_written("/elsewhere/a.mid", root)
        'file:///elsewhere/a.mid'
        >>> _source_written("jar:file:///data/package/MTD.zip!/MTD/x.mid", root)
        'jar:MTD.zip!/MTD/x.mid'
        >>> published = _published_addresses({"/elsewhere": "https://example.org/raw/0123abc"})
        >>> _source_written("/elsewhere/a b.mid", root, published)
        'https://example.org/raw/0123abc/a%20b.mid'
    """
    if source is None:
        return None
    if source.startswith("jar:"):
        text, mark, member = source.removeprefix("jar:").partition("!/")
        if not mark:
            return source
    else:
        text, mark, member = source, "", ""
    path = _file_path(text)
    if path is None:
        return source
    reference = _reference(path, root, published)
    return f"jar:{reference}{mark}{member}" if mark else reference


def _warn_local_sources(pairs: Iterable[tuple[Parse, Parse]], root: Path) -> None:
    """Warn once, with a ``UserWarning`` at the first frame outside the
    library, of each parse source that a write names by its ``file:`` URI:
    *pairs* holds each parse as the bundle holds it with the parse as the
    package lying at *root* writes it (:func:`_parse_written`).

    Such a source lies outside *root* and no ``published`` mapping covers
    it, so the package names a path of the machine writing it, which a
    package published for others to read should not hold; nothing else
    changes, and the package reads back on that machine.
    """
    local = sorted(
        {
            held.source
            for held, written in pairs
            if held.source is not None
            and written.source is not None
            and written.source.removeprefix("jar:").startswith("file:")
        }
    )
    if not local:
        return
    named = ", ".join(repr(source) for source in local)
    if len(local) == 1:
        found = f"The parse source {named} lies"
        written = "is written as its file: URI, a path"
        where = "it is"
    else:
        found = f"The parse sources {named} lie"
        written = "are written as their file: URIs, paths"
        where = "each is"
    _warn(
        f"{found} outside the package's root '{root.resolve()}' and {written} "
        f"on the machine writing. To publish the package, name where {where} "
        f"published with published={{<the folder or archive holding it>: "
        f"<its public URL>}}."
    )


def _source_read(source: str | None, root: Path) -> str | None:
    """A parse's *source* read from a package lying at *root*, as the
    library holds a source (the inverse of :func:`_source_written`): a
    reference resolved against *root*, a ``file:`` URI as its path, an
    archive's member with its archive's ``file:`` URI; a URI of any other
    scheme as it stands.

    Examples:
        >>> from pathlib import Path
        >>> root = Path("/data/package")
        >>> _source_read("scores/a%20b.mid", root)
        '/data/package/scores/a b.mid'
        >>> _source_read("file:///elsewhere/a.mid", root)
        '/elsewhere/a.mid'
        >>> _source_read("jar:MTD.zip!/MTD/x.mid", root)
        'jar:file:///data/package/MTD.zip!/MTD/x.mid'
    """
    if source is None:
        return None
    if source.startswith("jar:"):
        archive, mark, member = source.removeprefix("jar:").partition("!/")
        if not mark or urlsplit(archive).scheme:
            return source
        return f"jar:{(root / unquote(archive)).as_uri()}{mark}{member}"
    parts = urlsplit(source)
    if parts.scheme and len(parts.scheme) > 1:
        path = _file_path(source)
        return source if path is None else path.as_posix()
    return (root / unquote(source)).as_posix()


def _parse_written(parse: Parse, root: Path, published: _Addresses = ()) -> Parse:
    """*parse* with its source as a package lying at *root* writes it, the
    files *published* maps named by their public URLs."""
    source = _source_written(parse.source, root, published)
    return parse if source == parse.source else replace(parse, source=source)


def _parse_read(parse: Parse, root: Path) -> Parse:
    """*parse* read from a package lying at *root*, its source as the
    library holds it."""
    source = _source_read(parse.source, root)
    return parse if source == parse.source else replace(parse, source=source)


_LOCATING_COLUMNS = ("id", "kind", "location")
"""The registry's columns that locate a row's content: its ID, its kind and
the table its ``location`` names."""


def _read_parses(
    registries: Sequence[Path],
    root: Path,
    named: Sequence[str],
    what: str,
    *,
    rows: str = "events",
) -> dict[str, Parse]:
    """The parses *named* by the *rows* of *what*, read from the Parse
    tables the non-event rows of the registries lying at *registries*
    (every one the manifest names) locate, each by ID.

    Raises:
        ValueError: If a parse is located by no non-event row, or its
            table holds no row of it.
        timetoshare.tables.TableError: If a Parse table breaks a rule.
    """
    if not named:
        return {}
    # The rows of the parses named, in the three columns that locate them.
    located = pa.concat_tables(
        [
            read_table(path, ids=named, columns=_LOCATING_COLUMNS, type="Registry")
            for path in registries
        ]
        or [
            pa.table(
                {column: pa.array([], pa.string()) for column in _LOCATING_COLUMNS}
            )
        ],
        promote_options="default",
    )
    located = located.filter(
        _filled(pc.equal(located.column("kind"), pa.scalar("Parse")), pa.scalar(False))
    )
    found: dict[str, Parse] = {}
    for location in distinct_strings(located.column("location")):
        path = _location_path(root, location)
        if path is None or not path.exists():
            continue
        ids = located.filter(pc.equal(located.column("location"), pa.scalar(location)))
        table = read_table(path, ids=distinct_strings(ids.column("id")), type="Parse")
        check_parses(table)
        for row in table.to_pylist():
            found.setdefault(row["id"], _parse_read(Parse.from_row(row), root))
    missing = [parse_id for parse_id in named if parse_id not in found]
    if missing:
        raise ValueError(
            f"The {rows} of {what} name the parse {quote_id(missing[0])}, which "
            f"no Parse table the registry's non-event rows locate holds: a row "
            f"names the parse that made it."
        )
    return found


def _content_reader(
    kind: str,
    entries: list[tuple[Path, pa.Array]],
    unit: Any,
    number_type: Any,
) -> Callable[[], pa.Table]:
    """The reader of the content of one family's events of *kind*: each
    pre-parsed table of *entries* read by the IDs given, when first asked."""

    def read() -> pa.Table:
        parts = []
        for path, ids in entries:
            table = read_table(path, ids=ids, type=kind)
            parts.append(
                content_in_memory(
                    table, unit, number_type, f"{kind} table '{path.name}'"
                )
            )
        read = (
            parts[0]
            if len(parts) == 1
            else pa.concat_tables(parts, promote_options="default")
        )
        # A column the family's events of the kind hold no value in is
        # another family's (the table spans them); a declared one is kept.
        declared = set(pre_parsed_schema(kind).names)
        return read.select(
            [
                name
                for name in read.column_names
                if name in declared or read.column(name).null_count < read.num_rows
            ]
        )

    return read


#: The kinds of the registry's non-event rows of timelines and virtual timelines.
_TIMELINE_KINDS = pa.array(["Timeline", "VirtualTimeline"], pa.string())


def _projected_timelines(
    path: Path, events: pa.Table, manifest: Mapping[str, Any]
) -> list[str]:
    """The timelines of the package whose registry lies at *path* that the
    Projections among *events*, a manifest's rows of it, may stand for events
    of: the manifest's own and, of the other timelines their
    ``projection_of`` names, those the registry holds a timeline's non-event
    row of, read by those IDs alone. A Projection on a timeline two
    manifests share may stand for an event of either."""
    own = {
        timeline
        for timeline in axes_by_id(timetoshare.with_bare_ids(manifest))
        if isinstance(timeline, str)
    }
    index = events.schema.get_field_index("projection_of")
    declared = events.schema.field(index).type if index >= 0 else None
    if (
        declared is None
        or not pa.types.is_struct(declared)
        or declared.get_field_index("timeline_id") < 0
    ):
        # The registry check refuses the missing or mistyped column.
        return sorted(own)
    sources = events.column("projection_of").combine_chunks()
    named = distinct_strings(pc.struct_field(sources, "timeline_id"))
    others = [timeline for timeline in named if timeline not in own]
    if not others:
        return sorted(own)
    held = read_table(path, ids=others, columns=["id", "kind"], type="Registry")
    timelines = held.column("id").filter(
        pc.is_in(held.column("kind"), value_set=_TIMELINE_KINDS)
    )
    return sorted(own | set(distinct_strings(timelines)))


def _install_registry(
    bundle: AlignmentBundle,
    resource: Resource,
    path: Path,
    root: Path,
    manifest: Mapping[str, Any],
    filtered: bool,
    registries: Sequence[Path],
) -> bool:
    """Install the event rows of the registry *resource* names (lying at
    *path*) in the families of the bundle's timelines (``_read_tables``),
    their parses located by the non-event rows of *registries*.

    Each family takes its rows through its registry
    (:meth:`EventRegistry.add_rows <timetoalign.storage.EventRegistry.add_rows>`),
    which passes over a row the manifest states already, holds each
    timeline long enough for its rows and checks every Box against its
    shape; its content is read from the pre-parsed tables the rows locate
    when the family's events are first read. Only the rows of the
    timelines the resource lists are read, whether the manifest is read
    from a package or alone: a registry beside it may hold other
    manifests' rows, which are passed over. The rows are checked against
    the manifest first; a Projection may stand for an event of a timeline
    the manifest lacks, since that timeline may belong to another manifest
    sharing the registry. Read from a package (*filtered*), the timeline
    must be one of a manifest of the package (``_projected_timelines``);
    read alone, the manifest passes over it.

    Returns:
        Whether a row is of a kind other than Projection and Box.
    """
    what = f"the registry '{path.name}'"
    rows = read_table(path, timelines=resource.timelines, type="Registry")
    events = rows.filter(pc.invert(_is_non_event(rows)))
    if filtered:
        check_registry(
            events,
            manifest,
            projected_timelines=_projected_timelines(path, events, manifest),
        )
    else:
        check_registry(events, manifest)
    if not events.num_rows:
        return False
    memory = registry_rows_in_memory(events, what)
    named = distinct_strings(memory.column("parse_id"))
    parses = _read_parses(registries, root, named, what)
    timelines = memory.column("timeline_id").combine_chunks()
    held = pc.unique(timelines)
    roots = [bundle._root_of(str(timeline_id)) for timeline_id in held.to_pylist()]
    root_ids = pa.array([family.id for family in roots], pa.string())
    family_of = root_ids.take(pc.index_in(timelines, value_set=held))
    for family in {family.id: family for family in roots}.values():
        own = memory.filter(pc.equal(family_of, pa.scalar(family.id)))
        located: dict[str, list[tuple[Path, pa.Array]]] = {}
        stored = own.filter(own.column("location").is_valid())
        for (kind, location), where in _pairs(stored):
            target = _location_path(root, location)
            if target is None:
                # An absolute URI names content outside the package.
                continue
            if not target.exists():
                first = stored.column("id")[int(where[0])].as_py()
                raise ValueError(
                    f"The {kind} {quote_id(first)} of {what} names the location "
                    f"{location!r}, where no table lies in the package."
                )
            ids = stored.column("id").combine_chunks().take(pa.array(where, pa.int64()))
            located.setdefault(kind, []).append((target, ids))
        contents = {
            kind: _content_reader(kind, entries, family.unit, family.number_type)
            for kind, entries in located.items()
        }
        family.registry.add_rows(
            own,
            contents,
            [parses[key] for key in distinct_strings(own.column("parse_id"))],
            registered=True,
        )
    kinds = set(distinct_strings(memory.column("kind")))
    return bool(kinds - set(ALWAYS_WRITTEN_KINDS))


def _pairs(rows: pa.Table) -> list[tuple[tuple[str, str], np.ndarray]]:
    """The positions of *rows* by their ``kind`` and ``location``, each pair once."""
    if not rows.num_rows:
        return []
    keys = pa.Table.from_arrays(
        [
            rows.column("kind"),
            rows.column("location"),
            pa.array(np.arange(rows.num_rows), pa.int64()),
        ],
        names=["kind", "location", "at"],
    )
    grouped = keys.group_by(["kind", "location"], use_threads=False).aggregate(
        [("at", "list")]
    )
    return [
        ((str(kind), str(location)), np.asarray(at, dtype=np.int64))
        for kind, location, at in zip(
            grouped.column("kind").to_pylist(),
            grouped.column("location").to_pylist(),
            grouped.column("at_list").to_pylist(),
            strict=True,
        )
    ]


def _read_tables(self: AlignmentBundle, path: Path, data: Mapping[str, Any]) -> bool:
    """Implement :meth:`AlignmentBundle._read_tables`."""
    directory = path.parent
    root, listed = _package_root(path, data)
    carried: dict[str, Path] = {}
    read: list[tuple[Resource, Path]] = []
    for resource in self.resources:
        if not resource.is_table:
            continue
        # A table, the registry among them, is a file or a folder of parts.
        target = resource.path_in(directory)
        if not (target.is_dir() if resource.names_folder else target.is_file()):
            continue
        if resource.type not in _READ_TYPES:
            carried[resource.id] = Path(os.path.abspath(target))
            continue
        read.append((resource, target))
    self._carried_tables = carried
    # A package's manifest shares its registry and MatchClaim table with the
    # package's other manifests.
    self._shared_tables = frozenset(
        resource.id
        for resource in self.resources
        if listed and resource.is_table and resource.type in _READ_TYPES
    )
    others = False
    registries = [target for resource, target in read if resource.type == "Registry"]
    for resource, target in read:
        if resource.type == "Registry":
            others |= _install_registry(
                self, resource, target, root, data, listed, registries
            )
    # A MatchClaim's node may lie on a timeline of another manifest of the
    # package, which its registries list; their paths are kept as read, so a
    # package moved afterwards is not followed.
    self._package_registries = tuple(registries) if listed else None
    # The MatchClaims last: a node may name a Projection. A MatchClaim table
    # beside a manifest read alone may hold other manifests' MatchClaims too:
    # the manifest keeps those of the timelines its resource lists.
    for resource, target in read:
        if resource.type == "MatchClaim":
            table = read_table(target, timelines=resource.timelines, type="MatchClaim")
            claims = MatchClaimField.from_package_table(table)
            named = distinct_strings(
                _flat_nodes(claims._struct_array())[0].field("parse_id")
            )
            parses = _read_parses(
                registries,
                root,
                named,
                f"the MatchClaim table '{target.name}'",
                rows="MatchClaims",
            )
            self.add_match_claim_field(claims, parses=parses.values())
    claim_tables = [
        target for resource, target in read if resource.type == "MatchClaim"
    ]
    if not listed or _sole_manifest(root):
        _hold_readings_read(self, registries, claim_tables, root)
    return others


def _sole_manifest(root: Path) -> bool:
    """Whether the ``package.yaml`` of the package at *root* lists one manifest."""
    document = loads((root / PACKAGE_FILE).read_text(encoding="utf-8"))
    return len(document.get("manifests") or ()) == 1


def _hold_readings_read(
    self: AlignmentBundle,
    registries: Sequence[Path],
    claim_tables: Sequence[Path],
    root: Path,
) -> None:
    """Give the bundle's families back the parses the registries lying at
    *registries* locate that no row names: neither an event row of those
    registries nor a MatchClaim of the tables lying at *claim_tables*,
    whichever manifest the row belongs to.

    Such a parse is a reading that made no events (a score's measures read
    for its structure alone), written with its Parse row all the same
    (:meth:`EventRegistry.hold_readings
    <timetoalign.storage.EventRegistry.hold_readings>`). Its row links it to
    no timeline: it is found by its source. So every timeline of the trees
    the manifest holds holds it as a reading, without rows, and a later
    write holds it again; a parse a row names is held with that row alone.

    Called for a manifest read alone, or the one manifest of a package.
    Known limit: a manifest of a package of several manifests is given
    none of these parses, since nothing in the files ties such a parse to
    the manifest that made it, and giving each manifest all of them would
    attribute its siblings' readings to it. The package keeps their rows
    (a manifest written back into it adds rows and removes none); written
    elsewhere through a new package, such a manifest holds none of them.
    """
    located = {
        parse_id
        for path in registries
        for parse_id in _registry_strings(
            path, "id", "kind", pc.field("kind") == "Parse"
        )
    }
    if not located:
        return
    named = {
        parse_id
        for path in registries
        for parse_id in _registry_strings(
            path, "parse_id", "parse_id", pc.field("parse_id").isin(sorted(located))
        )
    }
    for path in claim_tables:
        nodes = read_table(path, columns=["nodes"], type="MatchClaim").column("nodes")
        flat = pc.list_flatten(nodes.combine_chunks())
        named.update(distinct_strings(pc.struct_field(flat, "parse_id")))
    unnamed = sorted(located - named)
    if not unnamed:
        return
    parses = list(_read_parses(registries, root, unnamed, "the registry").values())
    for tree in self._roots():
        for timeline_id in (tree.id, *(child for child, _ in tree._iter_descendants())):
            tree._registry.hold_readings(timeline_id, parses)


def _registry_strings(
    path: Path, column: str, by: str, where: pc.Expression
) -> set[str]:
    """The distinct strings of *column* in the rows *where* (a filter on the
    column *by*) keeps of the registry lying at *path*, a file or a folder
    of parts; a part lacking either column holds none. The filter is
    applied as each part is read, so only the rows it keeps are held."""
    found: set[str] = set()
    wanted = {column, by}
    for file in table_files(path):
        if not wanted <= set(pq.read_schema(file).names):
            continue
        table = pq.read_table(file, columns=[column], filters=where)
        found.update(distinct_strings(table.column(column)))
    return found


def _timelines_elsewhere(
    self: AlignmentBundle, wanted: Collection[str]
) -> frozenset[str]:
    """Implement :meth:`AlignmentBundle._timelines_elsewhere`.

    Reads the registries at the paths kept when the package was read.
    """
    if not self._package_registries or not wanted:
        return frozenset()
    found: set[str] = set()
    for path in self._package_registries:
        held = read_table(
            path, ids=sorted(wanted), columns=["id", "kind"], type="Registry"
        )
        timelines = held.column("id").filter(
            pc.is_in(held.column("kind"), value_set=_TIMELINE_KINDS)
        )
        found.update(distinct_strings(timelines))
    return frozenset(found)


def _held_entry(tabled: Sequence[Resource], table_type: str) -> Resource | None:
    """The first entry of *table_type* among *tabled*, the one naming its table."""
    return next((resource for resource in tabled if resource.type == table_type), None)


def _non_event_rows_of(
    manifest: Mapping[str, Any],
    location: str,
    claims: tuple[pa.Array, str] | None,
    parses: tuple[pa.Array, str] | None,
) -> pa.Table:
    """The non-event rows of a manifest written (in the file form) at
    *location*, of its MatchClaims and of its parses (their IDs and
    their table's URL), in the Registry's columns, in that order."""
    parts = [non_event_rows_of(timetoshare.with_bare_ids(manifest), location)]
    for given, kind in ((claims, "MatchClaim"), (parses, "Parse")):
        if given is not None:
            parts.append(table_non_event_rows(given[0], kind, given[1]))
    return non_event_table(pa.concat_tables(parts))


def _written_parses(bundle: AlignmentBundle, tables: EventTables) -> tuple[Parse, ...]:
    """The parses a package holds of *bundle*: those its event rows name
    or its timelines were read from (*tables*), those its MatchClaims' nodes
    name (:attr:`AlignmentBundle.match_claim_parses`), each once (the
    events' where several hold it), sorted by ID."""
    found = {parse.id: parse for parse in tables.parses}
    for parse in bundle.match_claim_parses:
        found.setdefault(parse.id, parse)
    return tuple(found[key] for key in sorted(found))


def _kept_parses(
    parses: Sequence[Parse], target: Path, root: Path, published: _Addresses
) -> pa.Table:
    """The Parse table of *parses* to write at *target*, for a manifest
    alone in the folder *root*: each source written as that folder holds it,
    the files *published* maps by their public URLs
    (:func:`_source_written`); a parse the table lying there holds
    under its ID, of the same content but its date and log, is that
    parse, written with the date it was first written with and its log
    (:func:`_held_with_log`); every other as the bundle holds it. A log
    column no parse fills is left out
    (:func:`~timetoalign.storage.registry.parse_table`)."""
    held: dict[str, Parse] = {}
    if target.is_file():
        for row in read_table(target, type="Parse").to_pylist():
            held.setdefault(row["id"], Parse.from_row(row))
    pairs = [(parse, _parse_written(parse, root, published)) for parse in parses]
    _warn_local_sources(pairs, root)
    rows = []
    for _, parse in pairs:
        kept = held.get(parse.id)
        same = kept is not None and _without_run_columns(kept) == _without_run_columns(
            parse
        )
        rows.append(_held_with_log(kept, parse) if kept is not None and same else parse)
    table = parse_table(rows)
    return table.replace_schema_metadata({TYPE_METADATA_KEY: "Parse"})


def _held_with_log(held: Parse, parse: Parse) -> Parse:
    """*held*, the parse of *parse*'s ID written before, to write again for
    *parse* (one run of the same parse): *held* itself where it carries a
    log (``log`` or ``log_url``), else *held* with *parse*'s ``log`` and
    ``log_url``, its date kept."""
    if held.log is not None or held.log_url is not None:
        return held
    return replace(held, log=parse.log, log_url=parse.log_url)


def _stale_pre_parsed(registry: Path, root: Path, kept: set[Path]) -> list[Path]:
    """The pre-parsed files and the Parse table the registry lying at
    *registry* (a manifest's alone in the folder *root*) locates that nothing
    names once the write replacing it is done: the files of the kinds the new
    registry no longer holds, and a file the write places elsewhere (a Parse
    table read beside the manifest, written in ``tables/``). *kept* holds the
    files the write writes and those a resource of the written manifest
    names, a folder such a resource names keeping every file in it; none of
    them is stale. A file outside the folder is never one of them."""
    if not (registry.is_file() or registry.is_dir()):
        return []
    rows = read_table(registry, columns=["kind", "location"], type="Registry")
    if "location" not in rows.column_names or "kind" not in rows.column_names:
        return []
    # The event rows and the Parse rows: the rows locating a file of their own.
    others = pa.array(
        [kind for kind in NON_EVENT_KINDS if kind != "Parse"], pa.string()
    )
    rows = rows.filter(
        pc.invert(
            _filled(pc.is_in(rows.column("kind"), value_set=others), pa.scalar(False))
        )
    )
    stale: list[Path] = []
    for location in distinct_strings(rows.column("location")):
        target = _location_path(root, location)
        if target is None or not target.is_file():
            continue
        if any(target == held or target.is_relative_to(held) for held in kept):
            continue
        if not target.resolve().is_relative_to(root.resolve()):
            continue
        stale.append(target)
    return stale


def _write_tables(
    self: AlignmentBundle,
    path: Path,
    *,
    events: bool = False,
    published: _Addresses = (),
) -> bool:
    """Implement :meth:`AlignmentBundle._write_tables`."""
    directory = path.parent
    tables = event_tables(self.registry, events=events)
    claims = self.match_claim_table
    parses = _written_parses(self, tables)
    # The registry locates the Parse table: written for the parses of
    # MatchClaims as well, its non-event rows alone where no event is.
    with_events = tables.rows.num_rows > 0 or bool(parses)
    kinds = {
        *(("Registry",) if with_events else ()),
        *(("MatchClaim",) if len(claims) else ()),
    }
    # A table carried as it stands names no table written.
    tabled = [
        resource
        for resource in self.resources
        if resource.is_table and resource.id not in self._carried_tables
    ]
    for resource in tabled:
        if resource.type not in kinds:
            continue
        if resource.names_folder or resource.id in self._shared_tables:
            held = "folder" if resource.names_folder else "package table"
            raise NotImplementedError(
                f"The resource {quote_id(resource.id)} names the {held} "
                f"{resource.url!r} for its {resource.type} rows: "
                f"AlignmentBundle.to_file writes a manifest's tables as single "
                f"files, in the folder 'tables/' beside it unless a resource "
                f"places them, and does not write into a package's tables, "
                f"which other manifests may share; write the bundle into its "
                f"package with Package.write_bundle."
            )
    if not kinds:
        return False
    taken = {
        **self._scope_ids(),
        **{r.id: f"resource {quote_id(r.id)}" for r in self.resources},
    }
    planned: dict[str, Resource] = {}
    for kind, timelines in (
        ("Registry", tables.timelines),
        ("MatchClaim", _claim_timelines(claims.table)),
    ):
        if kind not in kinds:
            continue
        held = _held_entry(tabled, kind)
        url = held.url if held is not None else table_url(kind)
        if held is not None and set(held.timelines) == set(timelines):
            timelines = list(held.timelines)
        if held is None:
            resource_id = Resource._table_id(kind, url)
            taken = _refuse_held_ids(
                [(resource_id, f"resource {quote_id(resource_id)}")], taken
            )
        else:
            resource_id = held.id
        planned[kind] = Resource(
            resource_id, kind, tuple(timelines), url, PARQUET_MEDIA_TYPE
        )
    # An entry of a type not written stays where its file lies; a folder of
    # such a type, and a table carried, stay as they are.
    kept = {id(r) for r in self.resources if r.id in self._carried_tables} | {
        id(r)
        for r in tabled
        if r.type not in kinds
        and (r.names_folder or resource_path(directory, r.url).is_file())
    }

    def resources_with(written: Mapping[str, Resource]) -> list[Resource]:
        """The bundle's resources, each entry written in place of the first
        entry of its type, the new ones last."""
        pending = dict(written)
        resources: list[Resource] = []
        for r in self.resources:
            if not r.is_table or id(r) in kept:
                resources.append(r)
            elif r is _held_entry(tabled, r.type) and r.type in pending:
                resources.append(pending.pop(r.type))
        return resources + list(pending.values())

    # A table a carried entry names as a single file is written there: a
    # location already held is kept (the first entry of a type naming one).
    held_files: dict[str, str] = {}
    for r in self.resources:
        if r.id in self._carried_tables and not r.names_folder:
            held_files.setdefault(r.type, r.url)

    files: list[tuple[Path, pa.Table]] = []
    if with_events:
        urls = {kind: held_files.get(kind, table_url(kind)) for kind in tables.contents}
        rows = tables.located(urls)
        parse_url = held_files.get("Parse", table_url("Parse"))
        with _validated_by_the_file():
            manifest = _to_dict(self, minimal=False, resources=resources_with(planned))
        claim_ids = (
            (claims.table.column("id").combine_chunks(), planned["MatchClaim"].url)
            if "MatchClaim" in planned
            else None
        )
        parse_ids = pa.array([parse.id for parse in parses], pa.string())
        non_events = _non_event_rows_of(
            manifest,
            quote(path.name),
            claim_ids,
            (parse_ids, parse_url) if len(parse_ids) else None,
        )
        registry = pa.concat_tables([non_events, rows]).replace_schema_metadata(
            {TYPE_METADATA_KEY: "Registry"}
        )
        files.append((resource_path(directory, planned["Registry"].url), registry))
        if len(parse_ids):
            target = resource_path(directory, parse_url)
            files.append((target, _kept_parses(parses, target, directory, published)))
        for kind, content in tables.contents.items():
            files.append((resource_path(directory, urls[kind]), content))
    written = {target for target, _ in files}
    # A file a resource of the written manifest names is never stale, a
    # carried one included.
    named = {
        resource_path(directory, r.url) for r in resources_with(planned) if r.is_table
    }
    stale = (
        _stale_pre_parsed(
            resource_path(directory, planned["Registry"].url),
            directory,
            written | named,
        )
        if with_events
        else []
    )
    undo = _Undo()
    try:
        for target in stale:
            undo.keep(target)
            target.unlink()
        hidden: list[tuple[Path, Path]] = []
        for target, table in files:
            undo.folder(target.parent)
            veiled = target.with_name(f".{target.name}")
            undo.keep(veiled)
            undo.keep(target)
            _write_package_file(table, veiled)
            hidden.append((veiled, target))
        if "MatchClaim" in planned:
            claim_path = resource_path(directory, planned["MatchClaim"].url)
            undo.folder(claim_path.parent)
            undo.keep(claim_path)
            claims.to_parquet(claim_path)
        for veiled, target in hidden:
            os.replace(veiled, target)
    except BaseException:
        undo.restore()
        raise
    self.resources = [
        _described_again(r, directory, written) if r.id in self._carried_tables else r
        for r in resources_with(
            {
                kind: Resource.of_file(
                    resource_path(directory, resource.url),
                    id=resource.id,
                    type=kind,
                    timelines=list(resource.timelines),
                    url=resource.url,
                )
                for kind, resource in planned.items()
            }
        )
    ]
    return True


def _described_again(
    resource: Resource, directory: Path, written: set[Path]
) -> Resource:
    """A carried table's entry *resource*, its size and digest stated anew
    where it states either and the write replaced its file (*written*, for a
    manifest in *directory*); else as it is."""
    if resource.names_folder or (resource.size is None and resource.integrity is None):
        return resource
    path = resource_path(directory, resource.url)
    if path not in written:
        return resource
    data = path.read_bytes()
    return replace(resource, size=len(data), integrity=Integrity.of_bytes(data))


def _claim_timelines(table: pa.Table) -> list[str]:
    """The timelines a MatchClaim table's rows name on any node, sorted."""
    named = pc.unique(_node_timelines(table.column("nodes"))[0])
    return sorted(value for value in named.to_pylist() if isinstance(value, str))


def _node_timelines(nodes: Any) -> tuple[pa.Array, pa.Array]:
    """The timeline of every node of a MatchClaim ``nodes`` column, flattened,
    and the row each node belongs to."""
    lists = _flat(nodes)
    return (
        pc.struct_field(pc.list_flatten(lists), "timeline_id"),
        pc.list_parent_indices(lists),
    )


def _first_node_timelines(nodes: Any) -> pa.Array:
    """Per row of a MatchClaim ``nodes`` column, the timeline of its first
    node: the timeline a MatchClaim's ID lies on."""
    return pc.struct_field(pc.list_element(_flat(nodes), 0), "timeline_id")


def _to_dict(
    self: AlignmentBundle,
    *,
    minimal: bool = True,
    events: bool = False,
    external_references: bool = False,
    resources: Sequence[Resource] | None = None,
) -> dict[str, Any]:
    """Implement :meth:`AlignmentBundle.to_dict`; the manifest names
    *resources* in place of the bundle's where they are given."""
    groups = [self.groups[group_id] for group_id in sorted(self.groups)]
    manifest = Manifest(
        id=self.id if self._id_given else None,
        name=self.name,
        meta=self.meta,
        statement_state=self._statement_state,
        prefixes=self._prefixes,
        styling=self.styling,
        band_orders=self._band_orders,
        has_graphical=self._has_graphical,
        measure_maps=self._measure_maps,
        resources=list(self.resources if resources is None else resources),
    )
    manifest._unknown_keys = self._unknown_keys
    return manifest.write(
        self._roots(),
        groups=[group._to_group_object() for group in groups],
        order={group.id: group.timeline_ids for group in groups},
        minimal=minimal,
        events=events,
        external_references=external_references,
        table_prefixes=self.match_claim_table._used_prefixes(),
    )


# region Packages

#: The prefix of the names of the files the package writer mints.
_PART_PREFIX = "part"

#: The name of a registry folder's first part, which holds its non-event
#: rows and never an event row: a name sorting before every name the writer
#: mints (``part_`` and 13 base-36 characters), so that
#: ``timetoshare.tables.write_non_event_rows`` puts every new non-event row
#: into it.
_FIRST_PART = f"{_PART_PREFIX}_{'0' * 13}.parquet"

#: The column naming a row's timelines in a MatchClaim table: its nodes'.
_CLAIM_TIMELINES = ("nodes",)

#: The bytes of a mebibyte, the unit of :attr:`Chunks.max_mb` (GitHub's
#: limits are stated in it).
_MEBIBYTE = 2**20


@dataclass(frozen=True)
class Chunks:
    """The ``parquet_layout`` of size-based parts: each table a folder of
    Parquet files, a write's rows streamed into new parts, each closed once
    it reaches *max_mb* mebibytes.

    Rows are written in the order the bundles were staged, never sorted,
    and a part is closed, the next rows going into a new one, once the
    bytes written to it reach the limit, measured on the file after each
    row group of 65,536 rows, never by writing a table whole to measure
    it. A part therefore holds at most one row group and its footer beyond
    the limit, and every part but a table's last at least the limit less
    one row group. A write that removes rows (a manifest written again) rewrites
    the parts holding them, their rows kept then the new rows streamed into
    new parts; a part whose rows do not change is not written, so git
    stores nothing new for it. The default limit is 50 mebibytes, where
    GitHub starts warning about a file (it refuses one of 100).

    The limit applies to the parts a write writes, never to the others: a
    part written in another layout or under a larger limit, or of a table
    the write does not concern, keeps its size until a write rewrites it.

    Args:
        max_mb: The largest size of a part on disk, in mebibytes (2**20
            bytes).

    Raises:
        ValueError: If *max_mb* is not a finite number above zero.

    Examples:
        >>> Chunks()
        Chunks(max_mb=50)
        >>> Chunks(max_mb=0)
        Traceback (most recent call last):
        ...
        ValueError: A part's size limit is a number of mebibytes above zero, not 0.
    """

    max_mb: float = 50

    def __post_init__(self) -> None:
        if not (self.max_mb > 0 and math.isfinite(self.max_mb)):
            raise ValueError(
                f"A part's size limit is a number of mebibytes above zero, not "
                f"{self.max_mb!r}."
            )

    @property
    def max_bytes(self) -> int:
        """The limit in bytes."""
        return max(1, int(self.max_mb * _MEBIBYTE))


#: How a package writes its Parquet tables (:class:`Package`): one file per
#: table, one new part per write, or parts of at most a size.
ParquetLayout = Literal["file", "per_write"] | Chunks


def _checked_layout(layout: object) -> ParquetLayout:
    """*layout* as a :data:`ParquetLayout`.

    Raises:
        ValueError: If it is none.
    """
    if isinstance(layout, Chunks):
        return layout
    if layout == "file":
        return "file"
    if layout == "per_write":
        return "per_write"
    raise ValueError(
        f"A package's parquet_layout is 'file', 'per_write' or Chunks(max_mb=...), "
        f"not {layout!r}."
    )


def _layout_url(kind: str, layout: ParquetLayout) -> str:
    """The URL from the package's root at which a package of *layout*
    writes its table of *kind*: a file, or a folder (ending in ``/``).

    Examples:
        >>> [_layout_url(kind, "file") for kind in ("Registry", "Parse", "ScoreNote")]
        ['tables/registry.parquet', 'tables/parses.parquet', 'tables/ScoreNote.parquet']
        >>> [_layout_url(kind, Chunks()) for kind in ("Registry", "MatchClaim")]
        ['tables/registry/', 'tables/MatchClaim/']
    """
    url = table_url(kind)
    return url if layout == "file" else f"{url.removesuffix('.parquet')}/"


def _relative_url(url: str, folder: str) -> str:
    """The URL *url* (from the package's root, a folder's ending in ``/``)
    relative to *folder* (a path from the root): what a manifest lying
    there names."""
    path = unquote(urlsplit(url).path)
    relative = posixpath.relpath(path.rstrip("/"), folder)
    return quote(relative + ("/" if path.endswith("/") else ""), safe="/.")


def _claim_file_table(claims: MatchClaimField) -> pa.Table:
    """A bundle's MatchClaim table as a package file holds it.

    The package form (:attr:`MatchClaimField.package_table`), every row's
    provenance in its own cell, in the bundle's order; its metadata naming
    its type alone.
    """
    return claims.package_table.replace_schema_metadata(
        {TYPE_METADATA_KEY: "MatchClaim"}
    )


def _manifest_timelines(manifest: Mapping[str, Any]) -> frozenset[str]:
    """Every timeline ID of a manifest in the file form, at any depth, its
    virtual timelines' included."""
    bare = timetoshare.with_bare_ids(manifest)
    return frozenset(
        {
            *_timeline_ids(list(bare.get("timelines") or ())),
            *(entry["id"] for entry in bare.get("virtual_timelines") or ()),
        }
    )


def _rows_of(table: pa.Table, column: str, timelines: Any) -> pa.Array:
    """Whether each row of *table* names one of *timelines* in *column*."""
    if column not in table.column_names:
        return pa.repeat(pa.scalar(False), table.num_rows)
    listed = pa.array(sorted(timelines), pa.string())
    held = _filled(pc.is_in(table.column(column), value_set=listed), pa.scalar(False))
    return held.combine_chunks() if isinstance(held, pa.ChunkedArray) else held


def _claims_of(table: pa.Table, manifests: Iterable[Collection[str]]) -> pa.Array:
    """Whether each MatchClaim row of *table* belongs to one of *manifests*,
    each given by the timelines it holds.

    A MatchClaim belongs to every manifest holding at least two of its
    distinct timelines; one whose nodes all lie on one timeline belongs to
    the manifest holding that timeline. A claim's rows are routed by this
    rule: written with, and removed from the files for, the manifests it
    belongs to. A claim no manifest holds two timelines of belongs to none,
    which the package check refuses.
    """
    if "nodes" not in table.column_names:
        return pa.array(np.zeros(table.num_rows, dtype=bool))
    node_timelines, parents = _node_timelines(table.column("nodes"))
    return pa.array(_belonging(node_timelines, parents, table.num_rows, manifests))


@dataclass(frozen=True)
class _Copy:
    """A table a bundle carries, as the package holds it.

    Attributes:
        type: The resource's type, the type of the package's entry.
        source: Where the bundle read it, a file or a folder.
        target: Its path from the package's root (a folder's without the
            closing ``/``).
        folder: Whether it is a folder.
        copied: Whether the write copies it there; otherwise it lies there
            already (the bundle was read from it, or equal content lies at
            its name, or the write moves it there, :class:`_Move`).
        entry: The ``tables`` entry ``package.yaml`` lists for it: its
            type's one local entry, which holds it, a part or a subfolder.
    """

    type: str
    source: Path
    target: str
    folder: bool
    copied: bool
    entry: dict[str, Any]

    @property
    def entry_path(self) -> str:
        """The path from the package's root of the entry holding it, a
        folder's with its closing ``/``."""
        return unquote(urlsplit(self.entry["url"]).path)

    def location(self, folder: str) -> str:
        """The URL of the entry holding it, relative to *folder* (a path
        from the package's root): what a manifest lying there names."""
        return _relative_url(self.entry["url"], folder)


@dataclass(frozen=True)
class _Move:
    """A type's table listed as a single local file that a write moves into
    the type's folder, a second table of the type joining it.

    Attributes:
        type: The type.
        url: The file's entry URL as ``package.yaml`` lists it.
        old: The file's path from the package's root.
        copy: The file as the package holds it once moved (its ``target``
            in the type's folder, its ``entry`` the folder's).
    """

    type: str
    url: str
    old: str
    copy: _Copy


class _Held:
    """A table a bundle adds to a package, as the package holds it until it
    is written: in memory, or, once spilled, in a compressed Arrow IPC file
    of the package's staging folder, read back column by column.

    Attributes:
        schema: The table's schema.
        num_rows: Its number of rows.
        path: Its file, None while it is held in memory.
    """

    def __init__(self, table: pa.Table) -> None:
        self.schema = table.schema
        self.num_rows = table.num_rows
        self.path: Path | None = None
        self._table: pa.Table | None = table

    def spill(self, path: Path) -> None:
        """Write the table into the file *path* and hold it there alone."""
        assert self._table is not None
        options = pa.ipc.IpcWriteOptions(compression="zstd")
        with pa.ipc.new_file(str(path), self.schema, options=options) as writer:
            writer.write_table(self._table)
        self.path = path
        self._table = None

    def discard(self) -> None:
        """Remove its file, where it has one."""
        if self.path is not None:
            self.path.unlink(missing_ok=True)

    def read(self, columns: Sequence[str]) -> pa.Table:
        """Its columns *columns* (those it holds), with its number of rows."""
        names = [name for name in columns if name in self.schema.names]
        if not names:
            return pa.table({"": pa.nulls(self.num_rows)}).drop_columns([""])
        if self._table is not None:
            return self._table.select(names)
        assert self.path is not None
        options = pa.ipc.IpcReadOptions(
            included_fields=[self.schema.get_field_index(name) for name in names]
        )
        with pa.OSFile(str(self.path), mode="r") as source:
            return pa.ipc.open_file(source, options=options).read_all()


@dataclass(frozen=True)
class _Written:
    """A bundle as :meth:`Package.write_bundle` prepares it: what
    :meth:`Package.to_file` writes for it.

    Attributes:
        bundle: The bundle, as long as its caller holds it: the package
            states the manifest's resources in it once written, and keeps
            it alive no longer than its caller does.
        rows: Its registry's event rows, each pre-parsed row's location the
            URL of its kind's pre-parsed table (:meth:`Package._url`).
        contents: Its pre-parsed table of each kind.
        parses: The parses its event rows and its MatchClaims' nodes name.
        claims: Its MatchClaim table as a package file holds it, or None.
        removed: The timelines whose rows the write removes from the files
            on disk: the manifest's and the one it replaces; none for a
            package not written yet.
        carried: Each table the bundle carries, by its resource ID.
        moved: The single files listed for a type that the write moves into
            the type's folder.
        published: Where the files its parses read are published
            (:func:`_published_addresses`).
    """

    url: str
    bundle: Callable[[], AlignmentBundle | None]
    text: str
    media_type: str
    rows: _Held
    contents: dict[str, _Held]
    parses: tuple[Parse, ...]
    claims: _Held | None
    resources: list[Resource]
    timelines: frozenset[str]
    removed: frozenset[str]
    carried: dict[str, _Copy]
    moved: tuple[_Move, ...] = ()
    published: _Addresses = ()

    @property
    def tables(self) -> list[_Held]:
        """Every table it adds: its rows, its content, its MatchClaims."""
        claims = [] if self.claims is None else [self.claims]
        return [self.rows, *self.contents.values(), *claims]


def _collision(
    what: str, held_id: str, timeline: str, url: str, holder: str, place: str
) -> ValueError:
    """The refusal of the *what* *held_id* of *timeline* of the manifest at
    *url*, whose ID the *what* of timeline *holder* in *place* holds."""
    return ValueError(
        f"The {what} {quote_id(held_id)} of timeline {quote_id(timeline)} of the "
        f"manifest {url!r} cannot join the package: its ID is held by the {what} "
        f"of timeline {quote_id(holder)} in {place}; nothing is renamed."
    )


def _id_columns(written: _Written, claims: bool) -> tuple[pa.Array, pa.Array]:
    """The IDs of *written*'s MatchClaims (with *claims*) or of its events,
    each with the timeline it lies on (a MatchClaim's first node's)."""
    if claims:
        if written.claims is None:
            return pa.array([], pa.string()), pa.array([], pa.string())
        table = written.claims.read(["id", "nodes"])
        return (
            table.column("id").combine_chunks(),
            _first_node_timelines(table.column("nodes")),
        )
    held, column = written.rows, "timeline_id"
    table = held.read(["id", column])
    return (
        table.column("id").combine_chunks(),
        table.column(column).combine_chunks(),
    )


def _fixed_width(ids: pa.Array) -> np.ndarray:
    """*ids* (strings, none null) as a NumPy array of their UTF-8 bytes, of
    one width: each ID in as many bytes as the longest needs, where
    sorting and comparing follow code point order, as Arrow's and Python's
    do (an ID holds no control character, so no ``NUL`` is lost)."""
    # Joined anew: its offsets start at the first of its buffers.
    strings = pa.concat_arrays([_flat(ids).cast(pa.string())])
    n = len(strings)
    _, offset_buffer, data_buffer = strings.buffers()
    if offset_buffer is None or data_buffer is None:
        return np.zeros(n, dtype="S1")
    offsets = (
        pa.Array.from_buffers(pa.int32(), n + 1, [None, offset_buffer])
        .to_numpy()
        .astype(np.int64)
    )
    lengths = np.diff(offsets)
    width = max(int(lengths.max(initial=0)), 1)
    data = pa.Array.from_buffers(
        pa.uint8(), data_buffer.size, [None, data_buffer]
    ).to_numpy()
    out = np.zeros((n, width), dtype=np.uint8)
    for at in range(width):
        rows = np.flatnonzero(lengths > at)
        out[rows, at] = data[offsets[rows] + at]
    return out.view(f"S{width}").reshape(n)


@dataclass(frozen=True)
class _Level:
    """One sorted run of the IDs an :class:`_Ids` holds.

    Attributes:
        ids: The IDs, sorted (code point order, Arrow's and Python's alike),
            as fixed-width bytes (:func:`_fixed_width`) for binary search.
        timelines: Row for row, the index of the timeline each lies on
            (``_Ids._timelines``).
        place: Row for row, the index of its holder's place.
    """

    ids: np.ndarray
    timelines: np.ndarray
    place: np.ndarray

    @classmethod
    def of(cls, ids: np.ndarray, timelines: np.ndarray, place: np.ndarray) -> _Level:
        """The level of *ids* (with their timelines and places), sorted."""
        order = np.argsort(ids, kind="stable")
        return cls(ids[order], timelines[order], place[order])

    def __len__(self) -> int:
        return len(self.ids)


class _Ids:
    """IDs held in a package besides a bundle being written, each with the
    timeline it lies on and its holder's place: those of the files on disk,
    or of the bundles staged.

    The IDs are held in sorted levels, whose sizes at least halve from one
    to the next: adding a holder's IDs adds a level and joins the last
    levels while one is at most twice the size of the next, so each ID is
    sorted again a logarithmic number of times, and refusing a bundle's IDs
    searches each level once (a binary search per ID), whatever the number
    of holders. Removing a holder filters every level. An ID takes the
    bytes of the longest ID of its level, and its timeline and place four
    bytes each.
    """

    def __init__(self) -> None:
        self._levels: list[_Level] = []
        self._places: list[str] = []
        self._place_of: dict[str, int] = {}
        self._timelines: list[str | None] = [None]
        self._timeline_of: dict[str, int] = {}

    @classmethod
    def of(cls, parts: list[tuple[pa.Table, str]], column: str) -> _Ids:
        """The IDs of *parts*, each a table of ``id`` and *column* with the
        place its rows lie in, in one level."""
        held = cls()
        if not parts:
            return held
        held._push(
            _Level.of(
                _fixed_width(
                    pa.concat_arrays(
                        [table.column("id").combine_chunks() for table, _ in parts]
                    )
                ),
                held._codes(
                    pa.concat_arrays(
                        [table.column(column).combine_chunks() for table, _ in parts]
                    )
                ),
                np.concatenate(
                    [
                        np.full(table.num_rows, held._place(where), dtype=np.int32)
                        for table, where in parts
                    ]
                ),
            )
        )
        return held

    def _place(self, where: str) -> int:
        """The index of the place *where*, held from now on."""
        if where not in self._place_of:
            self._place_of[where] = len(self._places)
            self._places.append(where)
        return self._place_of[where]

    def _codes(self, timelines: pa.Array) -> np.ndarray:
        """Row for row, the index of each of *timelines* (0 for a null), each
        timeline held from now on."""
        encoded = _flat(timelines).cast(pa.string()).dictionary_encode()
        values = [t for t in encoded.dictionary.to_pylist() if isinstance(t, str)]
        for timeline in values:
            if timeline not in self._timeline_of:
                self._timeline_of[timeline] = len(self._timelines)
                self._timelines.append(timeline)
        known = np.array([self._timeline_of[t] for t in values] or [0], dtype=np.int32)
        indices = encoded.indices.fill_null(0).to_numpy(zero_copy_only=False)
        codes = known[indices]
        if encoded.indices.null_count:
            codes[np.asarray(encoded.indices.is_null())] = 0
        return codes

    def _push(self, level: _Level) -> None:
        """Hold *level*, joining the last levels while one is not more than
        twice the next."""
        if not len(level):
            return
        self._levels.append(level)
        while len(self._levels) > 1 and len(self._levels[-2]) <= 2 * len(
            self._levels[-1]
        ):
            last, before = self._levels.pop(), self._levels.pop()
            self._levels.append(
                _Level.of(
                    np.concatenate([before.ids, last.ids]),
                    np.concatenate([before.timelines, last.timelines]),
                    np.concatenate([before.place, last.place]),
                )
            )

    def add(self, ids: pa.Array, timelines: pa.Array, where: str) -> None:
        """Hold *ids*, each on the timeline of *timelines*, held at *where*."""
        if not len(ids):
            return
        self._push(
            _Level.of(
                _fixed_width(ids),
                self._codes(timelines),
                np.full(len(ids), self._place(where), dtype=np.int32),
            )
        )

    def remove(self, where: str) -> None:
        """Hold none of the IDs held at *where* any more."""
        place = self._place_of.get(where)
        if place is None:
            return
        levels = self._levels
        self._levels = []
        for level in levels:
            kept = level.place != place
            if kept.all():
                self._levels.append(level)
            elif kept.any():
                self._levels.append(
                    _Level(level.ids[kept], level.timelines[kept], level.place[kept])
                )

    def refuse(
        self,
        ids: pa.Array,
        timelines: pa.Array,
        what: str,
        url: str,
        *,
        twice: bool = True,
    ) -> None:
        """Refuse *ids* (each on the timeline of *timelines*, of the manifest
        at *url*) where one is held here at another place than the manifest
        at *url*, or (with *twice*) two of them are one.

        Raises:
            ValueError: Naming the first such ID and both holders.
        """
        if twice and len(ids) > 1:
            order = pc.sort_indices(ids).to_numpy()
            ordered = ids.take(order)
            repeated = pc.equal(ordered.slice(1), ordered.slice(0, len(ordered) - 1))
            if pc.any(repeated).as_py():
                at = pc.index(repeated, True).as_py()
                first, again = sorted((int(order[at]), int(order[at + 1])))
                raise _collision(
                    what,
                    ids[again].as_py(),
                    timelines[again].as_py(),
                    url,
                    timelines[first].as_py(),
                    f"the same manifest {url!r}",
                )
        if not self._levels or not len(ids):
            return
        own = _fixed_width(ids)
        itself = self._place_of.get(f"the manifest {url!r}")
        found: tuple[int, _Level, int] | None = None
        for level in self._levels:
            at = np.searchsorted(level.ids, own)
            near = np.minimum(at, len(level) - 1)
            hit = (at < len(level)) & (level.ids[near] == own)
            if itself is not None:
                hit &= level.place[near] != itself
            hits = np.flatnonzero(hit)
            if hits.size and (found is None or hits[0] < found[0]):
                found = (int(hits[0]), level, int(near[hits[0]]))
        if found is None:
            return
        first, level, holder = found
        raise _collision(
            what,
            ids[first].as_py(),
            timelines[first].as_py(),
            url,
            str(self._timelines[int(level.timelines[holder])]),
            self._places[int(level.place[holder])],
        )


class _Staged:
    """The IDs the bundles a package stages hold, kept as each is staged:
    staging a bundle checks its own IDs alone, against these, never the
    staged bundles' tables again.

    Attributes:
        owners: The manifest URL owning each timeline ID staged.
        ids: Of the events (``False``) and of the MatchClaims (``True``),
            each ID staged with its timeline, held at the place
            ``the manifest '<url>'`` (:class:`_Ids`).
    """

    def __init__(self) -> None:
        self.owners: dict[str, str] = {}
        self.ids: dict[bool, _Ids] = {False: _Ids(), True: _Ids()}
        self._staged: dict[str, _Written] = {}

    def refuse(self, written: _Written) -> None:
        """Refuse *written* where a timeline ID or an ID of its rows is held
        by a bundle staged at another URL.

        Raises:
            ValueError: Naming the first such ID and both holders.
        """
        _refuse_held_ids(
            [
                (
                    timeline_id,
                    f"timeline {quote_id(timeline_id)} of the manifest {written.url!r}",
                )
                for timeline_id in sorted(written.timelines)
            ],
            {
                timeline_id: f"a timeline of the manifest {self.owners[timeline_id]!r}"
                for timeline_id in written.timelines
                if self.owners.get(timeline_id, written.url) != written.url
            },
            scope="the package",
        )
        for claims in (False, True):
            ids, timelines = _id_columns(written, claims)
            self.ids[claims].refuse(
                ids,
                timelines,
                "MatchClaim" if claims else "event",
                written.url,
                twice=False,
            )

    def add(self, written: _Written) -> _Written | None:
        """Stage *written*, in place of the bundle staged at its URL, which is
        returned (None where none was)."""
        previous = self.remove(written.url)
        self._staged[written.url] = written
        self.owners.update(dict.fromkeys(written.timelines, written.url))
        for claims in (False, True):
            ids, timelines = _id_columns(written, claims)
            self.ids[claims].add(ids, timelines, f"the manifest {written.url!r}")
        return previous

    def remove(self, url: str) -> _Written | None:
        """Unstage the bundle staged at *url*, returned (None where none was)."""
        previous = self._staged.pop(url, None)
        if previous is None:
            return None
        for timeline_id in previous.timelines:
            if self.owners.get(timeline_id) == url:
                del self.owners[timeline_id]
        for claims in (False, True):
            self.ids[claims].remove(f"the manifest {url!r}")
        return previous


class _Undo:
    """What writing a package changes on disk, restored where the write fails.

    Every file is recorded before it is first changed: the bytes of one
    lying there, else that it is new; every folder created is recorded.
    """

    def __init__(self) -> None:
        self._kept: dict[Path, bytes] = {}
        self._new: list[Path] = []
        self._folders: list[Path] = []

    def keep(self, path: Path) -> None:
        """Record *path* before it is written, replaced or deleted."""
        if path in self._kept or path in self._new:
            return
        if path.exists():
            self._kept[path] = path.read_bytes()
        else:
            self._new.append(path)

    def created(self, paths: Iterable[Path]) -> None:
        """Record *paths* as new where another writer created them, in their
        name order."""
        for path in sorted(paths):
            if path not in self._kept and path not in self._new:
                self._new.append(path)

    def folder(self, path: Path) -> None:
        """Create the folder *path*, recording every folder created."""
        missing: list[Path] = []
        at = path
        while not at.exists():
            missing.append(at)
            at = at.parent
        path.mkdir(parents=True, exist_ok=True)
        self._folders.extend(reversed(missing))

    def restore(self) -> None:
        """Restore every file recorded: a new one removed, another written
        again with its bytes; then every folder created and left empty
        removed."""
        for path in reversed(self._new):
            path.unlink(missing_ok=True)
        for path, data in self._kept.items():
            temporary = path.with_name(f".{path.name}.restoring")
            temporary.write_bytes(data)
            os.replace(temporary, path)
        for folder in reversed(self._folders):
            try:
                folder.rmdir()
            except OSError:
                pass


# The parts of a package's tables. One mechanism writes the rows of every
# table type the package writes (the registry, the Parse table, the
# MatchClaim table, each pre-parsed table) into the parts of its layout:
# streamed in the order the rows come, a row group at a time, never sorted
# and never held whole.

#: The columns of a part read to find the rows a write removes or moves, by
#: table type: what names a row, its timelines and, in the registry, its
#: kind and location; a pre-parsed table's IDs alone.
_INDEX_COLUMNS = {
    "Registry": ("id", "kind", "location", "timeline_id"),
    "MatchClaim": ("id", *_CLAIM_TIMELINES),
    "Parse": ("id",),
}

#: Numbers the files parts are written into before they are named.
_WRITING = itertools.count()


def _read_index(kind: str, path: Path) -> pa.Table:
    """The index columns (:data:`_INDEX_COLUMNS`) of the part of a table of
    *kind* lying at *path*, those it holds."""
    names = pq.read_schema(path).names
    wanted = _INDEX_COLUMNS.get(kind, ("id",))
    return pq.read_table(path, columns=[name for name in wanted if name in names])


def _strings_of(table: pa.Table, name: str) -> pa.Array:
    """The column *name* of *table* as strings, all null where it lacks it."""
    if name not in table.column_names:
        return pa.nulls(table.num_rows, pa.string())
    return _flat(table.column(name)).cast(pa.string())


def _joined(arrays: Sequence[pa.Array], type_: pa.DataType) -> pa.Array:
    """*arrays* in one, of *type_*."""
    return pa.concat_arrays([pa.array([], type_), *arrays])


def _relocated(table: pa.Table, relocations: Mapping[str, str]) -> pa.Table:
    """*table*, registry rows, each event row's ``location`` naming a table
    the write moves (*relocations*) replaced by the URL it lies at once
    written."""
    if not relocations or "location" not in table.column_names:
        return table
    locations = _strings_of(table, "location")
    at = pc.index_in(locations, value_set=pa.array(list(relocations), pa.string()))
    moved = pc.and_(pc.is_valid(at), pc.invert(_is_non_event(table)))
    replaced = pc.if_else(
        moved, pa.array(list(relocations.values()), pa.string()).take(at), locations
    )
    index = table.schema.get_field_index("location")
    return table.set_column(
        index, pa.field("location", pa.string()), pa.chunked_array([replaced])
    )


@dataclass
class _Part:
    """A part of a package table as the package holds it, while a write
    removes rows from it.

    Attributes:
        path: Its file.
        index: Its index columns (:data:`_INDEX_COLUMNS`).
        removed: Row for row, whether the write removes it.
        relocated: Whether a row of it names a table the write moves.
    """

    path: Path
    index: pa.Table
    removed: np.ndarray
    relocated: bool = False

    @classmethod
    def of(cls, path: Path, index: pa.Table) -> _Part:
        """The part lying at *path*, of the index *index*
        (:func:`_read_index`)."""
        return cls(path, index, np.zeros(index.num_rows, dtype=bool))

    @property
    def touched(self) -> bool:
        """Whether the write removes or moves a row of it."""
        return bool(self.removed.any()) or self.relocated

    @property
    def loose(self) -> bool:
        """Whether it holds a registry's non-event row."""
        return "kind" in self.index.column_names and bool(
            pc.any(_is_non_event(self.index)).as_py()
        )

    def kept(self, relocations: Mapping[str, str]) -> Iterator[pa.Table]:
        """Its rows the write keeps, a row group at a time, in their order,
        each location naming a table the write moves (*relocations*) naming
        where it lies once written."""
        for rows in self._rows(~self.removed):
            yield _relocated(rows, relocations)

    def gone(self) -> pa.Table:
        """Its rows the write removes, read a row group at a time."""
        schema = pq.read_schema(self.path)
        return pa.concat_tables([schema.empty_table(), *self._rows(self.removed)])

    def _rows(self, wanted: np.ndarray) -> Iterator[pa.Table]:
        """Its rows *wanted* (row for row), a row group at a time, in their
        order, a row group holding none skipped."""
        start = 0
        with pq.ParquetFile(self.path) as file:
            for batch in file.iter_batches(batch_size=_ROW_GROUP_SIZE):
                stop = start + batch.num_rows
                mask = wanted[start:stop]
                start = stop
                if not mask.any():
                    continue
                rows = pa.Table.from_batches([batch])
                yield rows if mask.all() else rows.filter(pa.array(mask))


@dataclass(frozen=True)
class _Source:
    """Rows a write streams into a table: a bundle's rows staged, or the rows
    a part rewritten keeps.

    Attributes:
        holder: Who holds them, as a message names it.
        schema: Their schema.
        pieces: Their rows, a piece at a time, in their order.
    """

    holder: str
    schema: pa.Schema
    pieces: Callable[[], Iterable[pa.Table]]


class _Added:
    """The rows a write adds to a table of *kind*: each bundle's, with its
    holder as a message names it, in the order the bundles were staged.

    Attributes:
        kind: The table's type.
        parts: Each bundle's rows, with its holder.
        schema: The schema they are joined into (*empty*'s where there are
            none), stating the table's type alone.
    """

    def __init__(
        self, kind: str, parts: list[tuple[str, _Held]], empty: pa.Schema
    ) -> None:
        self.kind = kind
        self.parts = parts
        schema = (
            joined_schema([(holder, held.schema) for holder, held in parts], kind)
            if parts
            else empty
        )
        self.schema = schema.with_metadata({TYPE_METADATA_KEY: kind})

    @property
    def num_rows(self) -> int:
        """The number of rows added."""
        return sum(held.num_rows for _, held in self.parts)

    def sources(self) -> list[_Source]:
        """Each bundle's rows as a write streams them, one bundle at a time."""
        return [
            _Source(
                holder, held.schema, lambda held=held: [held.read(held.schema.names)]
            )
            for holder, held in self.parts
        ]

    def table(self) -> pa.Table:
        """Every row added, in one table (:func:`joined_parts`)."""
        if not self.parts:
            return self.schema.empty_table()
        return joined_parts(
            [(holder, held.read(held.schema.names)) for holder, held in self.parts],
            self.kind,
        )


@dataclass
class _Change:
    """One table of a package as a write changes it.

    Attributes:
        kind: Its type.
        url: The URL from the package's root it lies at once written.
        held: The URL ``package.yaml`` lists it at now, None where it lists
            none.
        parts: Its parts as the package holds them, in file-name order.
        added: The rows the write adds.
        relocations: In the registry, each location naming a table the
            write moves, with the URL it lies at once written.
    """

    kind: str
    url: str
    held: str | None
    parts: list[_Part]
    added: _Added
    relocations: dict[str, str] = dataclass_field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.relocations:
            return
        moved = pa.array(list(self.relocations), pa.string())
        for part in self.parts:
            if "location" in part.index.column_names:
                held = pc.is_in(part.index.column("location"), value_set=moved)
                part.relocated = bool(pc.any(_filled(held, pa.scalar(False))).as_py())

    @property
    def converted(self) -> bool:
        """Whether the write converts it between a file and a folder."""
        return self.held is not None and self.held.endswith("/") != self.url.endswith(
            "/"
        )


def _plain(kind: pa.DataType) -> pa.DataType:
    """*kind* with every field inside it nullable, unnamed (a list's item)
    and without metadata: what a column's type is once written and read,
    whoever built it."""
    if pa.types.is_struct(kind):
        return pa.struct(
            [
                pa.field(kind.field(i).name, _plain(kind.field(i).type))
                for i in range(kind.num_fields)
            ]
        )
    if pa.types.is_list(kind):
        return pa.list_(_plain(kind.value_type))
    if pa.types.is_large_list(kind):
        return pa.large_list(_plain(kind.value_type))
    if pa.types.is_fixed_size_list(kind):
        return pa.list_(_plain(kind.value_type), kind.list_size)
    return kind


def _canonical(table: pa.Table, names: Sequence[str]) -> pa.Table:
    """The columns *names* of *table*, each in one chunk and of its
    :func:`_plain` type, without metadata."""
    columns = [_flat(table.column(name)) for name in names]
    return pa.Table.from_arrays(
        [column.cast(_plain(column.type)) for column in columns], names=list(names)
    )


def _holds_nan(array: pa.Array) -> bool:
    """Whether a float inside *array*, at any depth, is NaN."""
    kind = array.type
    if pa.types.is_floating(kind):
        return bool(pc.any(pc.is_nan(array)).as_py())
    if pa.types.is_struct(kind):
        return any(
            _holds_nan(_flat(pc.struct_field(array, [i])))
            for i in range(kind.num_fields)
        )
    if (
        pa.types.is_list(kind)
        or pa.types.is_large_list(kind)
        or pa.types.is_fixed_size_list(kind)
    ):
        return _holds_nan(_flat(pc.list_flatten(array)))
    return False


def _parquet_bytes(table: pa.Table) -> bytes:
    """*table* as the bytes of one Parquet file, which hold no value under a
    null and each NaN as it is: equal bytes, equal rows."""
    sink = pa.BufferOutputStream()
    pq.write_table(
        table,
        sink,
        row_group_size=max(1, table.num_rows),
        compression="none",
        write_statistics=False,
    )
    return sink.getvalue().to_pybytes()


def _by_identifier(table: pa.Table) -> pa.Table:
    """*table* in the order of its rows' ``id``, ``timeline_id`` and
    ``location`` (those it holds), so that two tables of the same rows in
    two orders compare equal. For comparing alone: no table is written in
    this order."""
    names = [
        name for name in ("id", "timeline_id", "location") if name in table.column_names
    ]
    if not names:
        return table
    return table.take(
        pc.sort_indices(table, sort_keys=[(name, "ascending") for name in names])
    )


def _same_rows(held: pa.Table, table: pa.Table) -> bool:
    """Whether *table* holds the rows of *held* exactly, in whatever order:
    every column both hold of one type and equal values, a NaN equal to a
    NaN; a column one lacks null throughout in the other. A column of
    another type (an ``int64`` given back as ``double``, a string as an
    integer) is another table, whatever its values: written, it reads back
    in its new type. Only what writing and reading cannot keep is set aside:
    the metadata, a nested field's nullability and the name of a list's
    item."""
    if held.num_rows != table.num_rows:
        return False
    held, table = _by_identifier(held), _by_identifier(table)
    for one, other in ((held, table), (table, held)):
        for name in one.column_names:
            if name not in other.column_names and (
                one.column(name).null_count != one.num_rows
            ):
                return False
    names = [name for name in held.column_names if name in table.column_names]
    held, table = _canonical(held, names), _canonical(table, names)
    if held.schema != table.schema:
        return False
    if held.equals(table):
        return True
    # Arrow's equality holds a NaN unequal to itself; the bytes of the two
    # tables written alike do not.
    if not any(_holds_nan(_flat(column)) for column in held.columns):
        return False
    return _parquet_bytes(held) == _parquet_bytes(table)


def _gives_back(change: _Change) -> bool:
    """Whether the rows *change* adds are exactly the rows it removes
    (:func:`_same_rows`): a bundle written again as it was. Only then are
    the rows removed and added read whole, both of the bundles written
    again."""
    gone = [part for part in change.parts if part.removed.any()]
    count = sum(int(part.removed.sum()) for part in gone)
    if not gone or count != change.added.num_rows:
        return False
    try:
        held = joined_parts([("", part.gone()) for part in gone], change.kind)
    except ValueError:
        # Rows of two parts holding a column in two types are no rows the
        # write gives back.
        return False
    return _same_rows(held, change.added.table())


def _conformed(rows: pa.Table, schema: pa.Schema) -> pa.Table:
    """*rows* in the columns and types of *schema* (:func:`joined_column`:
    each column cast, a column it lacks null)."""
    columns = []
    for field in schema:
        column = joined_column(rows, field)
        if not isinstance(column, pa.ChunkedArray):
            column = pa.chunked_array([column], field.type)
        columns.append(column)
    return pa.Table.from_arrays(columns, schema=schema)


def _file_name(kind: str, digest: bytes, folder: Path, taken: set[str]) -> str:
    """The name of a new part in *folder* of a table of *kind* whose rows
    hash to *digest*: ``part_`` and 13 base-36 characters minted from the
    type and the digest by a minter of that seed alone, so that equal
    content written alike is given one name in every run; drawn again where
    it is the registry's first part's (:data:`_FIRST_PART`), a part of that
    name lies there, is being written there (``.<name>``) or is *taken* by
    another part this write names."""
    minter = IdMinter(seed_from(_PART_PREFIX, kind, digest))
    while True:
        name = f"{minter.mint(_PART_PREFIX)}.parquet"
        if (
            name == _FIRST_PART
            or name in taken
            or (folder / name).exists()
            or (folder / f".{name}").exists()
        ):
            continue
        taken.add(name)
        return name


class _TableFile:
    """A Parquet file of a package table other than the registry, written as
    its rows come: row groups of at most 65,536 rows, zstd, statistics of
    every column, the page index; its metadata the schema's (naming its
    type) and the format version. Rows are held until they fill a row
    group, never longer.

    Args:
        path: The file.
        schema: The rows' schema.
    """

    def __init__(self, path: Path, schema: pa.Schema) -> None:
        metadata: dict[bytes | str, bytes | str] = dict((schema.metadata or {}).items())
        metadata[VERSION_METADATA_KEY.encode()] = timetoshare.SCHEMA_VERSION.encode()
        self._schema = schema.with_metadata(metadata)
        self._sink = pa.OSFile(str(path), mode="wb")
        self._writer = pq.ParquetWriter(
            self._sink,
            self._schema,
            compression="zstd",
            write_statistics=True,
            write_page_index=True,
        )
        self._buffer: list[pa.Table] = []
        self._buffered = 0

    def __exit__(self, kind: type[BaseException] | None, *_: object) -> None:
        if kind is None:
            self.close()
        else:
            self._writer.close()
            self._sink.close()

    @property
    def bytes_written(self) -> int:
        """The bytes handed to the file so far."""
        return self._sink.tell()

    def write(self, rows: pa.Table) -> None:
        """Append *rows* (of the file's schema)."""
        self._buffer.append(rows.replace_schema_metadata(self._schema.metadata))
        self._buffered += rows.num_rows
        while self._buffered >= _ROW_GROUP_SIZE:
            self._flush(_ROW_GROUP_SIZE)

    def close(self) -> None:
        """Write the rows held and the footer."""
        if self._buffered:
            self._flush(self._buffered)
        self._writer.close()
        self._sink.close()

    def _flush(self, n: int) -> None:
        """Write the first *n* rows held as a row group."""
        rows = pa.concat_tables(self._buffer)
        self._writer.write_table(rows.slice(0, n), row_group_size=n)
        rest = rows.slice(n)
        self._buffer = [rest] if rest.num_rows else []
        self._buffered = rest.num_rows


class _Parts:
    """The parts of a table of *kind* that a write streams rows into, in
    *folder*, in the order the rows come.

    The registry's parts are written by ``timetoshare.tables.RegistryWriter``,
    every other table's by :class:`_TableFile`. Where *limit* is given, a part
    is handed rows no further than the end of its current row group, and
    closed, the next rows going into a new one, once the bytes written to
    its file (``bytes_written``) reach the limit after a row group is
    flushed: exact to within one row group and the footer, without a part
    written whole to be measured. A part is named from the hash of the
    rows handed to it (:func:`_file_name`), the first *first* where that is
    given; each is written under a temporary name and renamed, at its close,
    to its hidden name (``.<name>``), which the caller renames into place.

    Args:
        kind: The table's type.
        schema: The rows' schema.
        folder: The folder the parts lie in.
        limit: The bytes at which a part is closed, None for no limit.
        undo: Where every file changed is recorded.
        taken: The part names the write has given.
        first: The file the first part becomes, written even where no row
            comes; None to name every part from its rows.

    Attributes:
        written: Each part closed: its hidden file with the part it becomes.
    """

    def __init__(
        self,
        kind: str,
        schema: pa.Schema,
        folder: Path,
        limit: int | None,
        undo: _Undo,
        taken: set[str],
        first: Path | None = None,
    ) -> None:
        self.kind = kind
        self.schema = schema
        self.folder = folder
        self.limit = limit
        self.undo = undo
        self.taken = taken
        self.first = first
        self.written: list[tuple[Path, Path]] = []
        self._file: RegistryWriter | _TableFile | None = None
        self._path = folder
        self._digest = hashlib.sha256()
        self._rows = 0

    @property
    def started(self) -> bool:
        """Whether a row has been handed to it."""
        return bool(self.written) or self._file is not None

    def write(self, rows: pa.Table) -> None:
        """Append *rows* (of its schema), closing a part and opening the
        next wherever one reaches the limit after a row group."""
        while rows.num_rows:
            if self._file is None:
                self._open()
            assert self._file is not None
            n = (
                rows.num_rows
                if self.limit is None
                else _ROW_GROUP_SIZE - self._rows % _ROW_GROUP_SIZE
            )
            piece = rows.slice(0, n) if n < rows.num_rows else rows
            self._file.write(piece)
            _stream_into(_HashSink(self._digest), piece)
            self._rows += piece.num_rows
            rows = rows.slice(piece.num_rows)
            if (
                self.limit is not None
                and self._rows % _ROW_GROUP_SIZE == 0
                and self._file.bytes_written >= self.limit
            ):
                self._close_part()

    def close(self) -> list[tuple[Path, Path]]:
        """Close the part open (opening the first where *first* is given and
        no row came), returning every part written."""
        if self.first is not None and not self.started:
            self._open()
        if self._file is not None:
            self._close_part()
        return self.written

    def abort(self) -> None:
        """Stop writing on a failure: the part open is closed and its file
        left to the record of changes, which removes it."""
        if self._file is not None:
            file, self._file = self._file, None
            file.__exit__(BaseException, None, None)

    def _open(self) -> None:
        self.undo.folder(self.folder)
        self._path = self.folder / f".writing-{next(_WRITING)}.parquet"
        self.undo.keep(self._path)
        self.undo.keep(self._path.with_name(f".{self._path.name}"))
        self._file = (
            RegistryWriter(self._path)
            if self.kind == "Registry"
            else _TableFile(self._path, self.schema)
        )
        self._digest = hashlib.sha256()
        self._rows = 0

    def _close_part(self) -> None:
        file, self._file = self._file, None
        assert file is not None
        file.close()
        if self.first is not None and not self.written:
            final = self.first
        else:
            name = _file_name(self.kind, self._digest.digest(), self.folder, self.taken)
            final = self.folder / name
        hidden = final.with_name(f".{final.name}")
        self.undo.keep(hidden)
        self.undo.keep(final)
        os.replace(self._path, hidden)
        self.written.append((hidden, final))


def _streamed(
    sources: Sequence[_Source],
    schema: pa.Schema,
    out: _Parts,
    loose: _Parts | None = None,
    head: _Source | None = None,
) -> list[tuple[Path, Path]]:
    """Stream the rows of *sources*, in order, conformed to *schema*, into
    *out*, a registry's non-event rows into *loose* where it is given (once
    one comes), after the rows of *head*, the part *loose* replaces, where
    that is given; every part written, each hidden file with the part it
    becomes."""
    try:
        for source in sources:
            for piece in source.pieces():
                rows = _conformed(piece, schema)
                if loose is not None:
                    mask = _is_non_event(rows)
                    if pc.any(mask).as_py():
                        if head is not None:
                            for held in head.pieces():
                                loose.write(_conformed(held, schema))
                            head = None
                        loose.write(rows.filter(mask))
                        rows = rows.filter(pc.invert(mask))
                if rows.num_rows:
                    out.write(rows)
        written = out.close()
        if loose is not None and loose.started:
            written = [*written, *loose.close()]
    except BaseException:
        out.abort()
        if loose is not None:
            loose.abort()
        raise
    return written


def _apply(
    change: _Change, layout: ParquetLayout, root: Path, undo: _Undo
) -> list[tuple[Path, Path]]:
    """Write *change* in *layout* into the package lying at *root*, every
    file changed recorded in *undo*: each part it writes under its hidden
    name (renamed into place by the caller), each part it rewrites deleted
    unless a part written takes its name.

    A write giving back exactly the rows it takes (:func:`_gives_back`), of
    a table it neither converts nor moves a row of, writes nothing. The
    parts a write rewrites are every part of a table it converts between a
    file and a folder, the one file in ``"file"``, else each part it removes
    or moves a row of; their rows kept, then the rows added, bundle by
    bundle in the order staged, stream in that order (:func:`_streamed`)
    into the one file (``"file"``), one new part (``"per_write"``), or new
    parts closed at the limit (:class:`Chunks`). A part no row of which the
    write changes is not written. In a registry folder, the non-event rows
    of a part rewritten go into its first part (:data:`_FIRST_PART`), which
    no event row ever goes into, after the rows the first part holds where
    it is not itself rewritten: the non-event rows of a source that cannot
    be read are never rebuilt, so none of them may be lost.

    Returns:
        Each hidden file written with the part it becomes.
    """
    kind = change.kind
    target = resource_path(root, change.url)
    folder = target if change.url.endswith("/") else target.parent
    if not change.converted and not any(part.relocated for part in change.parts):
        if not change.added.num_rows and not any(
            part.removed.any() for part in change.parts
        ):
            return []
        if _gives_back(change):
            return []
    rewritten = (
        change.parts
        if change.converted or layout == "file"
        else [part for part in change.parts if part.touched]
    )

    def kept(part: _Part) -> _Source:
        return _Source(
            f"'{part.path.relative_to(root).as_posix()}'",
            pq.read_schema(part.path),
            lambda: part.kept(change.relocations),
        )

    sources = [kept(part) for part in rewritten if not part.removed.all()]
    sources += change.added.sources()
    first = folder / _FIRST_PART
    held_first = [part for part in change.parts if part.path == first]
    head = (
        kept(held_first[0])
        if kind == "Registry"
        and change.url.endswith("/")
        and held_first
        and all(part.path != first for part in rewritten)
        and any(part.loose for part in rewritten)
        else None
    )
    schema = (
        joined_schema(
            [
                (source.holder, source.schema)
                for source in (sources if head is None else [head, *sources])
            ],
            kind,
        )
        if sources
        else change.added.schema
    ).with_metadata({TYPE_METADATA_KEY: kind})
    taken: set[str] = set()
    if change.url.endswith("/"):
        limit = layout.max_bytes if isinstance(layout, Chunks) else None
        out = _Parts(kind, schema, folder, limit, undo, taken)
    else:
        out = _Parts(kind, schema, folder, None, undo, taken, first=target)
    loose = (
        _Parts(kind, schema, folder, None, undo, taken, first=first)
        if kind == "Registry" and change.url.endswith("/")
        else None
    )
    written = _streamed(sources, schema, out, loose, head)
    finals = {final for _, final in written}
    for part in rewritten:
        if part.path not in finals:
            undo.keep(part.path)
            part.path.unlink()
    return written


class Package:
    """A TimeToShare package: a folder of manifests sharing their tables.

    ``package.yaml`` at the folder's root lists the package's manifests and
    its tables: the **registry** (the non-event rows, one per manifest
    element, MatchClaim and parse, and the event rows, one per event, each
    position on the axis of its timeline's root), the **Parse table**, one
    **pre-parsed table** per kind of event (each event's content keyed by
    its ID, without positions) and the **MatchClaim table**. A manifest
    names the registry and the MatchClaim table in its ``resources``, with
    the timelines whose rows it keeps; nothing in a file names a manifest.
    An event ID is held once among all events of the package, every kind; a
    MatchClaim ID once among its MatchClaims; a timeline ID, as this class
    writes a package, by one manifest.

    Every table is a Parquet file or a folder of Parquet files (its parts),
    read as one table; ``parquet_layout`` governs every Parquet file the
    package writes, for every table it writes, and is the writer's choice
    alone: nothing in a manifest or in ``package.yaml`` states it, beyond a
    table's URL naming a file or a folder. Its values:

    - ``"file"``: one file per table, rewritten whole, all in ``tables/``:
      ``tables/registry.parquet``, ``tables/parses.parquet``,
      ``tables/<Kind>.parquet``, ``tables/MatchClaim.parquet``.
    - ``"per_write"``: a folder per table (``tables/registry/``, ``tables/parses/``,
      ``tables/<Kind>/``, ``tables/MatchClaim/``), each write adding one new
      part: the rows kept of each part losing rows, then the rows it adds;
      each part losing rows deleted; the registry's non-event rows in its
      first part, as below.
    - :class:`Chunks` (the default, ``Chunks(max_mb=50)``): the same
      folders, a write's rows streamed into new parts, each closed once it
      reaches the limit (:class:`Chunks`). Parts are never merged, and a
      part losing rows is rewritten: its rows kept join the rows the write
      adds. A registry folder's first part, ``part_0000000000000.parquet``,
      holds non-event rows and never an event row; the non-event rows are
      written last, into the parts holding them, a new one into that first
      part (``timetoshare.tables.write_non_event_rows``), each part they
      rewrite rolling over at the limit as it is written, the first piece
      keeping its name and each further one named from its bytes, so that a
      non-event change never rewrites an event part. A MatchClaim's ID is minted, so the non-event rows of one
      manifest's MatchClaims lie in no particular part.

    In every layout the rows are written in the order the bundles were
    staged, each bundle's in its own order: no table is sorted, since
    readers never rely on the order of rows, and no table is held whole. A
    new part is named ``part_<13 base-36 characters>.parquet`` from its
    type and the hash of the rows written into it, so that building the
    same package again names its parts again.

    In every layout a table whose rows a write does not change is not
    written, and a part is rewritten only where its rows change (a value,
    or the type of a column: an ``int64`` column given back as ``double``
    is written as ``double``), so that
    writing the same bundles again leaves every file byte for byte as it
    was, and rewriting one manifest leaves every part holding none of its
    rows as it was. A package lying on disk in another layout than the
    argument has each table a write concerns (the registry and the Parse
    table always, the MatchClaim table and each pre-parsed table where the
    write adds or removes rows of it) converted between a file and a
    folder, ``package.yaml`` and every manifest naming the table rewritten
    to name it where it then lies, with the rest of the write. Opening a
    package never changes it.

    Memory: a bundle staged in a new package waits on disk, in a folder of
    the system's temporary directory (:func:`tempfile.mkdtemp`, so under
    ``TMPDIR``; where that directory is held in memory, so are the staged
    tables). :meth:`to_file` then streams them into the package's files, a
    bundle's table at a time, holding at most a row group (65,536 rows) of
    the table it writes beside the bundle's table it reads; so the peak
    memory of writing follows the largest bundle, not the package.

    :meth:`from_file` opens a package; :meth:`bundle` reads one of its
    manifests as an :class:`~timetoalign.alignment.AlignmentBundle`, every
    table filtered by the timelines its resources list and the events'
    content read when first asked for. :meth:`write_bundle` writes a bundle
    into the package as one of its manifests, and :meth:`to_file` writes a
    new package where it is told.

    Args:
        id: The package's IRI where it is published (its repository or
            DOI), or None.
        name: Its human-readable name, or None.
        parquet_layout: How the package writes every Parquet file of its
            tables: ``"file"``, ``"per_write"`` or :class:`Chunks`.

    Raises:
        ValueError: If *parquet_layout* is none of these.

    Examples:
        >>> import tempfile
        >>> from fractions import Fraction
        >>> from pathlib import Path
        >>> from timetoalign.alignment import AlignmentBundle, Package
        >>> from timetoalign.timelines import ContinuousLogicalTimeline
        >>> score = ContinuousLogicalTimeline(length=Fraction(4), uid="score")
        >>> _ = score.add_events(
        ...     [{"id": "n1", "event_type": "ScoreNote", "start": 0, "name": "C4"}]
        ... )
        >>> bundle = AlignmentBundle(id="piece")
        >>> _ = bundle.add_timeline(score)
        >>> package = Package(name="Pieces")
        >>> package.write_bundle(bundle, "piece.tts.yaml")
        >>> path = package.to_file(Path(tempfile.mkdtemp()) / "package.yaml")
        >>> package.manifests
        ['piece.tts.yaml']
        >>> [(table["type"], table["url"]) for table in package.tables]
        [('Registry', 'tables/registry/'), ('Parse', 'tables/parses/'), ('ScoreNote', 'tables/ScoreNote/')]
        >>> read = Package.from_file(path).bundle("piece.tts.yaml")
        >>> read.get_timeline("score").events.table.column("id").to_pylist()
        ['n1']
    """

    def __init__(
        self,
        id: str | None = None,  # noqa: A002
        name: str | None = None,
        *,
        parquet_layout: ParquetLayout = Chunks(),  # noqa: B008
    ) -> None:
        layout = _checked_layout(parquet_layout)
        document: dict[str, Any] = {
            "timetoshare": timetoshare.SCHEMA_VERSION,
            "manifests": [],
            "tables": [],
        }
        if id is not None:
            document["id"] = id
        if name is not None:
            document["name"] = name
        timetoshare.validate_package(document)
        self._document = document
        self._layout: ParquetLayout = layout
        self._path: Path | None = None
        self._pending: dict[str, _Written] = {}
        self._staged = _Staged()
        self._on_disk: dict[str, frozenset[str]] = {}
        self._indices: dict[Path, pa.Table] | None = None
        self._staging: Path | None = None
        self._remove_staging: weakref.finalize | None = None
        self._spilled = 0

    @classmethod
    def from_file(
        cls,
        path: str | os.PathLike[str],
        *,
        parquet_layout: ParquetLayout = Chunks(),  # noqa: B008
    ) -> Package:
        """Open the package whose ``package.yaml`` lies at *path*.

        The file is read in any serialization of the format and validated
        (:func:`timetoshare.validate_package`); its manifests and tables
        are read when asked for (:meth:`bundle`). *parquet_layout* is how
        the package writes from now on (:class:`Package`); opening it changes
        nothing. A file a write cut short left hidden, which no reader
        reads, is removed: beside a table that is a file (its name with one
        or two ``.`` before it), in a table's folder or in a folder of
        ``tables/`` (a name starting with ``.`` and ending in ``.parquet``).

        Raises:
            FileNotFoundError: If no file lies at *path*.
            timetoshare.SchemaValidationError: If the file is no valid
                ``package.yaml``.
            ValueError: If *parquet_layout* is none of the layouts.
        """
        layout = _checked_layout(parquet_layout)
        path = Path(path)
        data = loads(path.read_text(encoding="utf-8"))
        timetoshare.validate_package(data)
        tables = path.parent / TABLES_FOLDER
        folders = (
            [tables, *(f for f in tables.iterdir() if f.is_dir())]
            if tables.is_dir()
            else []
        )
        for entry in data.get("tables") or ():
            target = _location_path(path.parent, entry["url"])
            if target is None:
                continue
            if entry["url"].endswith("/"):
                folders.append(target)
                continue
            for hidden in (f".{target.name}", f"..{target.name}"):
                target.with_name(hidden).unlink(missing_ok=True)
        for folder in folders:
            if folder.is_dir():
                for stray in folder.glob(".*.parquet"):
                    stray.unlink()
        package = cls.__new__(cls)
        package._document = data
        package._layout = layout
        package._path = path
        package._pending = {}
        package._staged = _Staged()
        package._on_disk = {}
        package._indices = None
        package._staging = None
        package._remove_staging = None
        package._spilled = 0
        return package

    def __repr__(self) -> str:
        return (
            f"Package(name={self.name!r}, manifests={len(self.manifests)}, "
            f"tables={len(self.tables)})"
        )

    @property
    def id(self) -> str | None:
        """The package's IRI, or None."""
        return self._document.get("id")

    @property
    def name(self) -> str | None:
        """The package's name, or None."""
        return self._document.get("name")

    @property
    def path(self) -> Path | None:
        """Where the package's ``package.yaml`` lies, or None for a package
        not written yet."""
        return self._path

    @property
    def parquet_layout(self) -> ParquetLayout:
        """How the package writes the Parquet files of its tables."""
        return self._layout

    @property
    def manifests(self) -> list[str]:
        """The URLs of the package's manifests, relative to its root, in the
        order ``package.yaml`` lists them."""
        return [entry["url"] for entry in self._document["manifests"]]

    @property
    def tables(self) -> list[dict[str, Any]]:
        """The package's tables as ``package.yaml`` lists them: each a
        ``type`` and a ``url`` (a folder's ending in ``/``), with the members
        given (``media_type``, a file's ``size`` and ``integrity``)."""
        return [dict(entry) for entry in self._document["tables"]]

    def bundle(self, url: str) -> AlignmentBundle:
        """The manifest at *url* as an :class:`~timetoalign.alignment.AlignmentBundle`.

        Read as :meth:`AlignmentBundle.from_file
        <timetoalign.alignment.AlignmentBundle.from_file>` reads a manifest
        that ``package.yaml`` lists: every table its resources name, a
        single file as a folder, is read filtered, its rows of the timelines
        the resource lists (a MatchClaim's either of whose timelines it
        lists), the other manifests' passed over; each event's content is
        read from its pre-parsed table, by ID, when its family's events are
        first read. A manifest read alone instead refuses a row of a
        timeline it lacks in a single file.

        Known limitation: a parse no row names (a reading that made no
        events, such as a score's measures read for its structure alone)
        is given back only where ``package.yaml`` lists one manifest.
        Nothing in the files ties such a parse to the manifest that made
        it, so a manifest of a package of several is given none of them;
        the package keeps their rows when the manifest is written back.

        Args:
            url: The manifest's URL as :attr:`manifests` lists it.

        Raises:
            KeyError: If the package lists no manifest at *url*, naming
                those it lists.
            ValueError: If the manifest is not written yet, or as
                ``AlignmentBundle.from_file`` refuses it.
        """
        from timetoalign.alignment.bundle import AlignmentBundle

        if url not in self.manifests:
            raise KeyError(
                f"The package lists no manifest {url!r}. Available manifests: "
                f"{self.manifests}"
            )
        if self._path is None or url in self._pending:
            raise ValueError(
                f"The manifest {url!r} is not written yet: write the package "
                f"(to_file) before reading it."
            )
        return AlignmentBundle.from_file(resource_path(self._path.parent, url))

    def write_bundle(
        self,
        bundle: AlignmentBundle,
        url: str,
        *,
        published: Mapping[str | os.PathLike[str], str] | None = None,
    ) -> None:
        """Write *bundle* into the package as its manifest at *url*.

        The manifest lies at *url* under the package's root, its resources
        naming the registry and the MatchClaim table where the package's
        layout places them (:class:`Package`; where ``package.yaml`` lists
        the table already in the layout's form, there), relative to the
        manifest and without size or digest, since other manifests' rows
        share them: the registry with the timelines holding its events, the
        MatchClaim table with the timelines its MatchClaims name; a resource
        that is no table (a recording) is kept. A table the bundle carries
        (a table resource
        of a type it does not read, or a MatchClaim table it holds no rows
        of) is copied into the package with its bytes, inside the one local
        table the package lists of its type (the folder ``package.yaml``
        lists for the type, else ``tables/<Type>/``): a file as a part of
        it, a folder as a subfolder, under its own name (a name holding
        other content: one seeded from the type and the table's content);
        its resource names that one table, with the timelines it lists, and
        no size or digest. One lying in the package already stays where it
        lies, and equal content lying at its name is that copy; the layout
        does not apply to it, and its rows are never rewritten. A type the
        package lists as a single file, of which the bundle carries another
        table, moves into the type's folder: the file is renamed into it,
        its entry replaced by the folder's, and every manifest naming it
        rewritten to name the folder. A folder holding Parquet files
        directly inside, which the format would not read as a subfolder,
        is a table of its own in ``tables/<Type>/``, which the package check
        refuses beside another local table of its type. The format reads
        such a table as the pre-parsed table of its type, keyed by
        ``id``: a Parquet table without an ``id`` column of strings is the
        package check's ``foreign_table``, so writing the
        package raises it and restores the package, while a folder holding
        no Parquet file (scans, recordings) is carried. A table resource of
        a type the bundle holds no rows of and does not carry is refused:
        the writer has no file to copy.

        Its events of every kind (:func:`~timetoalign.timelines.manifest.event_tables`)
        go into the registry in their order, each pre-parsed row naming the
        pre-parsed table of its kind. Their parses go into the Parse table
        (each parse once): a source that *published* maps is written as its
        public URL, any other lying under the package's root as its path
        from the root (read back, the file's path again), and one lying
        elsewhere as its ``file:`` URI, with one ``UserWarning`` per write
        naming every such source and the argument: a ``file:`` URI names a
        path on the machine writing, which a package published for others
        to read should not hold. Their
        content into the pre-parsed table of their kind and their
        MatchClaims (each row with its own provenance) into the MatchClaim
        table, each in the parts of the package's layout
        (:class:`Package`), a new part named
        ``part_<13 base-36 characters>.parquet`` from its type and the rows
        written into it, so that a rebuild names its parts again: the rows
        of every bundle a write writes (:meth:`to_file` writes every bundle
        staged at once) are streamed together, bundle by bundle; a column two bundles hold in two types is held
        in the one type holding both exactly (an ``int8`` and an ``int64``
        column as ``int64``), never in a type that may change a value. Last,
        the registry's non-event rows are written from the manifests and
        tables (``timetoshare.tables.write_non_event_rows``), a new one into
        a registry folder's first part, which holds no event row. A manifest the
        package holds at *url* already is replaced: the rows of its
        timelines and of the bundle's leave the parts holding them (a
        pre-parsed row by the ID of its event), each such part rewritten
        (one left without a row deleted), the other manifests' rows kept;
        its MatchClaims must be kept by the bundle, as
        :meth:`MatchClaimField.to_parquet
        <timetoalign.alignment.MatchClaimField.to_parquet>` requires, so a
        bundle holding none while the package holds MatchClaims of that
        manifest is refused, and a parse once written stays in the
        Parse table.

        Before anything is written, every ID is checked in memory: each
        event ID among every event of the package, every kind; each
        MatchClaim ID among its MatchClaims; each timeline ID among the
        timelines of its other manifests. A collision is refused, naming
        the ID and both holders; nothing is renamed. A new package (not
        written yet) stages the bundle, which :meth:`to_file` writes: the
        bundle's own IDs are checked against an index of the IDs staged, so
        staging N bundles costs in the number of their rows. A bundle staged
        is not kept: the manifest's text is, and the tables it adds (its
        registry rows, its content of each kind, its MatchClaims) wait,
        compressed, in a folder of the temporary directory
        (:func:`tempfile.mkdtemp`, under ``TMPDIR``) until :meth:`to_file`
        reads them back, one table at a time, and removes the folder; so
        what a package holds in memory while bundles are staged is their
        IDs alone, and writing it takes one table of the package at a time.
        A package lying
        on disk (:meth:`from_file`, or written by :meth:`to_file`) is
        written at once, ``package.yaml`` with it, and each call reads the
        whole package, however little it changes: the index columns of
        every part of the registry and of the MatchClaim table (``id``,
        timelines, ``kind``, ``location``, ``start``; once, for the ID
        check and the write) and the IDs of each pre-parsed table it
        writes; the whole Parse table; every part holding a row it changes,
        which it rewrites; then, through TimeToShare, the whole registry,
        every column, and every manifest, to rewrite the non-event rows
        (``timetoshare.tables.write_non_event_rows``), and the whole package
        again, to check it (:func:`timetoshare.tables.package_problems`).
        Its cost grows with the package, so a package of many manifests is
        built new, staging every bundle and writing them with one
        :meth:`to_file`. Once written, the bundle's :attr:`resources
        <timetoalign.alignment.AlignmentBundle.resources>` are the
        manifest's, and the tables it carries the package's copies (where
        its caller still holds it).

        A refusal leaves the package as it was, on disk and in memory: what
        can be checked in memory is checked before any file is written (the
        IDs, the bundle's resources, an opened package's format version);
        the new parts are written under names readers skip and renamed into
        place once the old ones are removed; and where the write or the
        package check after it fails, every file rewritten gets its bytes
        back, every new file is removed. This holds for an exception, not
        for a process killed between the removal of the old parts and the
        renaming of the new ones: the package then lacks the rows of the
        manifests written, until they are written again (:meth:`from_file`
        removes the new files left hidden).

        Args:
            bundle: The bundle.
            url: The manifest's location relative to the package's root,
                such as ``bach.tts.yaml``.
            published: Where the files the bundle's parses read are
                published: each local folder, archive or file, a path, with
                the absolute URL it is published at. A file it maps, or one
                lying in a folder it maps, is written as that URL, the
                file's path from the folder appended (percent-encoded); a
                member of a ZIP archive as ``jar:<archive URL>!/<member>``,
                the archive's URL found by the same rule. The deepest path
                mapped wins, and a mapping wins over the package's root.
                So a dataset read from a local copy names its files where
                its readers find them, for instance ``{"MTD.zip":
                "https://zenodo.org/records/1/files/MTD.zip"}`` or
                ``{"data": "https://github.com/o/r/raw/<commit>"}``. The
                files are read nowhere: the parses keep their IDs and
                digests.

        Raises:
            ValueError: If an address *published* gives is no absolute URL
                (a path, or a ``file:`` URL); if *url* leaves the package's
                root or names no file in it, an ID collides, the bundle cannot be written as a
                manifest, names a table of a type it holds no rows of that
                it does not carry or whose file no longer lies where it was
                read (the writer has nothing to copy), or its
                MatchClaims do not keep the ones the package holds for it,
                or an opened package is of another format version, before
                anything is written; if the package check refuses the
                package written, with everything restored.

        Warns:
            UserWarning: Once per write (here for an opened package, else
                when :meth:`to_file` writes it), if a parse's source lies
                outside the package's root and *published* maps neither it
                nor a folder holding it, naming each such source and the
                argument: it is written as its ``file:`` URI, a path on the
                machine writing, which a published package should not hold.
        """
        addresses = _published_addresses(published)
        url = self._manifest_url(url)
        self._indices = {}
        try:
            written = replace(self._prepared(bundle, url), published=addresses)
            entries = self._document["manifests"]
            listed = url in self.manifests
            previous = self._staged.add(written)
            self._pending[url] = written
            if not listed:
                entries.append({"url": url, "media_type": written.media_type})
            try:
                if self._path is None:
                    self._stage(written)
                else:
                    self._write()
            except BaseException:
                self._staged.remove(url)
                del self._pending[url]
                for held in written.tables:
                    held.discard()
                if previous is not None:
                    self._staged.add(previous)
                    self._pending[url] = previous
                if not listed:
                    entries.pop()
                raise
            if previous is not None:
                for held in previous.tables:
                    held.discard()
        finally:
            self._indices = None

    def to_file(self, path: str | os.PathLike[str]) -> Path:
        """Write the package: every bundle staged, then ``package.yaml``.

        ``package.yaml`` is written in canonical YAML, every manifest listed
        explicitly and one table entry per type, a file or a folder as the
        package's layout places it (:class:`Package`). Every bundle staged
        is written in one go, the rows of them all placed together in the
        parts of the layout (:meth:`write_bundle`). Once written, the
        package is checked whole (:func:`timetoshare.tables.package_problems`),
        and its first problem is raised.

        A refusal leaves the package as it was: on disk, every file
        rewritten gets its bytes back and every file and folder created is
        removed, ``package.yaml`` included; in memory, a new package stays
        unwritten with its bundles staged.

        Writing streams the staged tables into the package's files, a
        bundle's table at a time, in the order the bundles were staged; it
        holds at most a row group (65,536 rows) of the table it writes
        beside the bundle's table it reads, so the peak memory of a write
        follows the largest bundle, not the package. The staged tables are
        read back from the staging folder in the system's temporary
        directory (``TMPDIR``), which is removed once the package is
        written and kept when the write fails.

        Args:
            path: The ``package.yaml`` of a new package, in a folder holding
                none yet; a package opened or written before is written where
                it lies.

        Returns:
            The path written.

        Raises:
            ValueError: If *path* is not named ``package.yaml``, a new package
                would be written over a file lying there, a package lying
                elsewhere would be written at *path*, an opened package is
                of another format version, or the package check finds a
                problem.

        Warns:
            UserWarning: Once, if a parse's source lies outside the
                package's root and its bundle's ``published``
                (:meth:`write_bundle`) maps neither it nor a folder holding
                it: it is written as its ``file:`` URI, a path on the
                machine writing, which a published package should not hold.
        """
        path = Path(path)
        if self._path is None:
            if path.name != PACKAGE_FILE:
                raise ValueError(
                    f"A package's file is named {PACKAGE_FILE!r}, not {path.name!r}."
                )
            if path.exists():
                raise ValueError(
                    f"'{path}' exists already: a new package is written into a "
                    f"folder holding none; open that one with Package.from_file."
                )
            self._path = path
            try:
                self._write()
            except BaseException:
                self._path = None
                raise
            return path
        if os.path.abspath(path) != os.path.abspath(self._path):
            raise ValueError(
                f"The package lies at '{self._path}' and is written there, not at "
                f"'{path}': its manifests and tables lie beside it."
            )
        self._write()
        return self._path

    # Staging a bundle.

    def _stage(self, written: _Written) -> None:
        """Move the tables *written* adds into the package's staging folder
        (a folder of the temporary directory, made with the first bundle
        staged), so that a package not written yet holds none of them in
        memory; :meth:`to_file` reads them back, table by table."""
        if self._staging is None:
            self._staging = Path(tempfile.mkdtemp(prefix="timetoalign-package-"))
            self._remove_staging = weakref.finalize(
                self, shutil.rmtree, self._staging, ignore_errors=True
            )
        for held in written.tables:
            self._spilled += 1
            held.spill(self._staging / f"{self._spilled}.arrow")

    def _unstage(self) -> None:
        """Remove the staging folder, every bundle staged being written."""
        if self._remove_staging is not None:
            self._remove_staging()
        self._staging = self._remove_staging = None

    # Preparing a bundle.

    def _manifest_url(self, url: str) -> str:
        """*url* as the package lists a manifest at it: a relative path under
        the package's root, normalised.

        Raises:
            ValueError: If it names a scheme, a host, a query, a fragment or
                a folder, leaves the root, or names ``package.yaml`` or the
                tables' folder.
        """
        parts = urlsplit(url)
        path = posixpath.normpath(parts.path) if parts.path else ""
        if (
            parts.scheme
            or parts.netloc
            or parts.query
            or parts.fragment
            or not path
            or parts.path.endswith("/")
            or path.startswith(("/", "../"))
            or path in (".", "..", PACKAGE_FILE)
            or path.split("/")[0] == TABLES_FOLDER
        ):
            raise ValueError(
                f"A manifest of a package lies at a file path relative to its "
                f"root, outside {TABLES_FOLDER}/, not at {url!r}."
            )
        return path

    def _prepared(self, bundle: AlignmentBundle, url: str) -> _Written:
        """What writing *bundle* at *url* writes, every ID checked."""
        from timetoalign.alignment.claim_events import refuse_unheld_events

        refuse_unheld_events(bundle)
        tables = event_tables(bundle.registry, events=True)
        claims = bundle.match_claim_table
        claim_table = _claim_file_table(claims) if len(claims) else None
        written_types = {"Registry", *(("MatchClaim",) if len(claims) else ())}
        folder = posixpath.dirname(url) or "."
        carried, moved = self._carried(bundle, written_types, url)
        resources: list[Resource] = []
        for resource in bundle.resources:
            placed = carried.get(resource.id)
            if placed is not None:
                location = placed.location(folder)
                if location.endswith("/"):
                    # A folder states no size and no digest.
                    resources.append(
                        replace(resource, url=location, size=None, integrity=None)
                    )
                else:
                    resources.append(replace(resource, url=location))
            elif not resource.is_table:
                resources.append(resource)
        held: dict[str, str] = {}
        for resource in bundle.resources:
            if resource.is_table and resource.id not in carried:
                held.setdefault(resource.type, resource.id)
        taken = {
            **bundle._scope_ids(),
            **{r.id: f"resource {quote_id(r.id)}" for r in resources},
        }
        named = {"Registry": tables.timelines}
        if claim_table is not None:
            named["MatchClaim"] = _claim_timelines(claim_table)
        for kind, timelines in named.items():
            location = _relative_url(self._url(kind), folder)
            resource_id = held.get(kind)
            if resource_id is None:
                resource_id = Resource._table_id(kind, location)
            taken = _refuse_held_ids(
                [(resource_id, f"resource {quote_id(resource_id)}")], taken
            )
            resources.append(
                Resource(
                    resource_id, kind, tuple(timelines), location, PARQUET_MEDIA_TYPE
                )
            )
        form = replace(bundle._file_form or _NEW_FILE, events=False)
        with _validated_by_the_file():
            manifest = _to_dict(bundle, minimal=False, resources=resources)
        if not form.styling:
            manifest = {
                key: value for key, value in manifest.items() if key != "graphical"
            }
        timetoshare.validate(manifest)
        text = timetoshare.dumps_file(manifest, form)
        timelines = _manifest_timelines(manifest)
        before = self._disk_manifest_timelines(url)
        written = _Written(
            url=url,
            bundle=weakref.ref(bundle),
            text=text,
            media_type=(
                "application/yaml"
                if form.serialization == "yaml"
                else "application/json"
            ),
            rows=_Held(
                tables.located({kind: self._url(kind) for kind in tables.contents})
            ),
            contents={kind: _Held(table) for kind, table in tables.contents.items()},
            parses=_written_parses(bundle, tables),
            claims=None if claim_table is None else _Held(claim_table),
            resources=resources,
            timelines=timelines,
            removed=timelines | before if self._path is not None else frozenset(),
            carried=carried,
            moved=moved,
        )
        self._refuse_held(written)
        if before:
            # Every MatchClaim of the manifest replaced is kept, even by a
            # bundle holding none.
            self._refuse_unless_succeeding(claims, before)
        return written

    def _url(self, kind: str) -> str:
        """The URL from the package's root at which the package's table of
        *kind* lies once written: the local entry ``package.yaml`` lists for
        it, where it is in the form of the package's layout (a file, or a
        folder), else the layout's URL (:func:`_layout_url`)."""
        target = _layout_url(kind, self._layout)
        held = self._local_entry(kind)
        if held is not None and held[0]["url"].endswith("/") == target.endswith("/"):
            return held[0]["url"]
        return target

    def _carried(
        self, bundle: AlignmentBundle, written: set[str], url: str
    ) -> tuple[dict[str, _Copy], tuple[_Move, ...]]:
        """Where the package holds each table *bundle* carries, by resource
        ID, and the single files listed for a type that writing it moves
        into the type's folder.

        Every table resource of a type the bundle writes no rows of
        (*written*), and every table the bundle carries
        (``_carried_tables``), is carried: placed by :meth:`_placed`, beside
        the copies of the bundles staged at other URLs, inside its type's
        one local entry. A type ``package.yaml`` lists as a single local
        file, of which the bundle carries another table, moves into the
        type's folder: that file is placed there first, under its own name.

        Raises:
            ValueError: If such a resource is not carried by the bundle (it
                was never read from a file) or its file or folder no longer
                lies where the bundle read it, naming it and why.
        """
        reserved = {
            placed.target: placed
            for staged in self._pending.values()
            if staged.url != url
            for placed in (
                *staged.carried.values(),
                *(move.copy for move in staged.moved),
            )
        }
        moves = {
            move.type: move
            for staged in self._pending.values()
            if staged.url != url
            for move in staged.moved
        }
        sources: list[tuple[Resource, Path]] = []
        for resource in bundle.resources:
            if not resource.is_table:
                continue
            source = bundle._carried_tables.get(resource.id)
            what = (
                f"The resource {quote_id(resource.id)} of the bundle "
                f"{quote_id(bundle.id)} names the table {resource.url!r} of the "
                f"type {resource.type}"
            )
            if source is None:
                if resource.type in written:
                    continue
                raise ValueError(
                    f"{what}, of which the bundle holds no rows, and the bundle "
                    f"was not read from it (built in code, or its file missing "
                    f"when it was read): the package writer copies such a table "
                    f"into the package from the file the bundle was read with and "
                    f"has none to copy; nothing is written."
                )
            if not (source.is_dir() if resource.names_folder else source.is_file()):
                raise ValueError(
                    f"{what}, which the bundle carries from '{source}', where no "
                    f"{'folder' if resource.names_folder else 'file'} lies any "
                    f"more: the package writer has nothing to copy into the "
                    f"package; nothing is written."
                )
            sources.append((resource, source))
        own: list[_Move] = []
        for resource, source in sources:
            held = self._local_entry(resource.type)
            if resource.type in moves or held is None:
                continue
            entry, old = held
            if entry["url"].endswith("/") or self._inside(source) == old:
                continue
            assert self._path is not None
            moved = self._named(
                resource.type,
                self._path.parent / old,
                False,
                f"{TABLES_FOLDER}/{resource.type}",
                reserved,
            )
            move = _Move(resource.type, entry["url"], old, replace(moved, copied=False))
            moves[resource.type] = move
            own.append(move)
            reserved[move.copy.target] = move.copy
        found: dict[str, _Copy] = {}
        for resource, source in sources:
            placed = self._placed(resource, source, reserved, moves)
            reserved[placed.target] = placed
            found[resource.id] = placed
        return found, tuple(own)

    def _local_entry(self, kind: str) -> tuple[dict[str, Any], str] | None:
        """The local table entry ``package.yaml`` lists for *kind* (the first,
        should it list several) and its path from the package's root (a
        folder's without its closing ``/``), None where it lists none."""
        for entry in self._document["tables"]:
            if entry["type"] == kind:
                path = _entry_path(entry)
                if path is not None:
                    return entry, path
        return None

    def _inside(self, source: Path) -> str | None:
        """The path of *source* from the package's root, None where it lies
        outside or the package is not written yet."""
        if self._path is None:
            return None
        try:
            return source.resolve().relative_to(self._path.parent.resolve()).as_posix()
        except ValueError:
            return None

    def _placed(
        self,
        resource: Resource,
        source: Path,
        reserved: Mapping[str, _Copy],
        moves: Mapping[str, _Move],
    ) -> _Copy:
        """Where the package holds the table of *resource* the bundle carries
        from *source*: where it lies, if the package lists it there (the
        file moved where *moves* moves it); else inside its type's one local
        entry (the folder ``package.yaml`` lists for the type, else
        ``tables/<Type>/``), a file as a part of it, a folder as a subfolder
        of it, by :meth:`_named`. A folder holding Parquet files directly
        inside is no subfolder, whose Parquet files the format does not
        read: it is an entry of its own in ``tables/<Type>/``."""
        inside = self._inside(source)
        move = moves.get(resource.type)
        if move is not None and inside == move.old:
            return move.copy
        held = self._local_entry(resource.type)
        base = f"{TABLES_FOLDER}/{resource.type}"
        if held is not None:
            entry, path = held
            if inside == path:
                return _Copy(
                    resource.type,
                    source,
                    path,
                    resource.names_folder,
                    False,
                    {
                        key: value
                        for key, value in entry.items()
                        if key in ("type", "url", "media_type", "size", "integrity")
                    },
                )
            if entry["url"].endswith("/"):
                base = path
        if resource.names_folder and table_files(source):
            return self._named(resource.type, source, True, base, reserved, own=True)
        return self._named(resource.type, source, resource.names_folder, base, reserved)

    def _named(
        self,
        kind: str,
        source: Path,
        folder: bool,
        base: str,
        reserved: Mapping[str, _Copy],
        *,
        own: bool = False,
    ) -> _Copy:
        """The copy of *source* (a file, or a *folder*) in the folder *base*
        (a path from the package's root): under its own name, or, where that
        name holds other content on disk or in *reserved* (the copies
        staged), under a name seeded from *kind* and its content; equal
        content lying at a name is that copy. Its entry is the folder
        *base*, or, *own*, the copy itself."""
        name = source.name
        stem = name if folder else Path(name).stem
        suffix = "" if folder else Path(name).suffix
        root = None if self._path is None else self._path.parent
        digest: str | None = None
        minter: IdMinter | None = None
        while True:
            target = f"{base}/{name}"
            url = target + "/" if own else base + "/"
            copy = _Copy(
                kind, source, target, folder, True, {"type": kind, "url": quote(url)}
            )
            staged = reserved.get(target)
            lying = None if root is None else root / target
            if staged is None and (lying is None or not lying.exists()):
                return copy
            if digest is None:
                digest = _content_digest(source)
            if staged is not None:
                if _content_digest(staged.source) == digest:
                    return staged
            elif lying is not None and _content_digest(lying) == digest:
                return replace(copy, copied=False)
            if minter is None:
                minter = IdMinter(seed_from(kind, digest))
            name = f"{minter.mint(stem)}{suffix}"

    def _disk_manifest_timelines(self, url: str) -> frozenset[str]:
        """The timelines of the manifest lying at *url* in the package on disk,
        none where none lies there."""
        if self._path is None or url not in self.manifests:
            return frozenset()
        held = self._on_disk.get(url)
        if held is None:
            path = resource_path(self._path.parent, url)
            held = (
                _manifest_timelines(loads(path.read_text(encoding="utf-8")))
                if path.is_file()
                else frozenset()
            )
            self._on_disk[url] = held
        return held

    def _files(self) -> Iterator[tuple[str, Path, str]]:
        """Each file of the package's tables on disk, once: its type, path and
        path from the package's root."""
        if self._path is None:
            return
        root = self._path.parent
        seen: set[Path] = set()
        for entry in self._document["tables"]:
            target = resource_path(root, entry["url"])
            if not target.exists():
                continue
            for file in table_files(target):
                resolved = file.resolve()
                if resolved in seen:
                    continue
                seen.add(resolved)
                yield entry["type"], file, file.relative_to(root).as_posix()

    def _refuse_held(self, written: _Written) -> None:
        """Refuse *written* where one of its IDs is held in the package by
        another manifest, before anything is written: on disk, every file's
        rows but those of the timelines the write removes; staged, the
        index of the bundles staged (:class:`_Staged`).

        Raises:
            ValueError: Naming the ID and both holders.
        """
        owners: dict[str, str] = {}
        if self._path is not None:
            for url in self.manifests:
                if url == written.url or url in self._pending:
                    continue
                for timeline_id in self._disk_manifest_timelines(url):
                    owners.setdefault(
                        timeline_id, f"a timeline of the manifest {url!r}"
                    )
        _refuse_held_ids(
            [
                (
                    timeline_id,
                    f"timeline {quote_id(timeline_id)} of the manifest {written.url!r}",
                )
                for timeline_id in sorted(written.timelines)
            ],
            owners,
            scope="the package",
        )
        # A package not written yet holds no file: its bundles' IDs are
        # checked against the index of those staged alone.
        manifests = (
            [written.removed, *(w.removed for w in self._pending.values())]
            if self._path is not None
            else []
        )
        removed = frozenset().union(*manifests)
        for claims in (False, True):
            column = "nodes" if claims else "timeline_id"
            parts: list[tuple[pa.Table, str]] = []
            for kind, file, name in self._files():
                if kind != ("MatchClaim" if claims else "Registry"):
                    continue
                rows = self._index(kind, file)
                columns = rows.column_names
                if "id" not in columns or column not in columns:
                    continue
                keep = pc.invert(
                    _claims_of(rows, manifests)
                    if claims
                    else _rows_of(rows, column, removed)
                )
                if not claims and "kind" in columns:
                    # The non-event rows hold the IDs of elements, MatchClaims
                    # and parses, not events.
                    keep = pc.and_(keep, pc.invert(_is_non_event(rows)))
                kept = rows.filter(keep)
                parts.append(
                    (
                        (
                            pa.table(
                                {
                                    "id": kept.column("id"),
                                    "timeline_id": _first_node_timelines(
                                        kept.column("nodes")
                                    ),
                                }
                            )
                            if claims
                            else kept.select(["id", column])
                        ),
                        f"'{name}'",
                    )
                )
            ids, timelines = _id_columns(written, claims)
            _Ids.of(parts, "timeline_id").refuse(
                ids, timelines, "MatchClaim" if claims else "event", written.url
            )
        self._staged.refuse(written)

    def _refuse_unless_succeeding(
        self, claims: MatchClaimField, before: frozenset[str]
    ) -> None:
        """Refuse *claims* unless they keep the MatchClaims the package holds
        for the manifest they replace (of its timelines *before*).

        Raises:
            ValueError: As :meth:`MatchClaimField.to_parquet` refuses a table
                not succeeding the one it is written over.
        """
        if self._path is None:
            return
        root = self._path.parent
        parts = [
            read_table(
                resource_path(root, entry["url"]), timelines=before, type="MatchClaim"
            )
            for entry in self._document["tables"]
            if entry["type"] == "MatchClaim"
            and resource_path(root, entry["url"]).exists()
        ]
        parts = [part for part in parts if part.num_rows]
        if not parts:
            return
        old = pa.concat_tables(parts, promote_options="default")
        claims._refuse_unless_succeeding(MatchClaimField.from_package_table(old))

    # Writing.

    def _write(self) -> None:
        """Write every bundle staged, then ``package.yaml``, then the
        registry's non-event rows, then check the package whole; restore the
        package where anything fails.

        In order: the format version of an opened package is checked, and
        the parses new to the package found (:meth:`_new_parses`); the
        tables the write concerns are gathered, each with its parts, the
        rows it removes from them and the rows it adds (:meth:`_changes`),
        and each is written in the package's layout (:func:`_apply`), each
        new part under a name starting with ``.``, which readers skip, each
        part left without a row deleted; a registry folder lacking its
        first part (:data:`_FIRST_PART`), which its non-event rows go into,
        is given an empty one; the new parts are renamed into place;
        ``package.yaml`` lists each table where it then lies, and every manifest naming a table the write
        moves between a file and a folder is rewritten to name it there
        (:meth:`_listed`); the tables the bundles carry are copied in and
        listed; the manifests and ``package.yaml`` are written; the
        non-event rows are written from them
        (``timetoshare.tables.write_non_event_rows``), in :class:`Chunks`
        each registry part rewritten rolling over at the limit as it is
        written, every further part it leaves recorded as new; the
        package is checked. Where a step raises, every file changed gets its bytes
        back, every file and folder created is removed, and the package's
        document is as it was; the bundles stay staged. Once written, a
        folder a table was moved out of is removed where it is left empty.

        Raises:
            ValueError: If an opened package is of another format version,
                or a parse is held under its ID with other content (before
                anything is written), or the package check finds a
                problem, its first.
        """
        assert self._path is not None
        version = self._document.get("timetoshare")
        if version != timetoshare.SCHEMA_VERSION:
            raise ValueError(
                f"The package at '{self._path}' is of the format version "
                f"{version!r}, and the library writes {timetoshare.SCHEMA_VERSION!r}: "
                f"a package holds files of one version; nothing is written."
            )
        root = self._path.parent
        pending = list(self._pending.values())
        removed = frozenset().union(*(written.removed for written in pending))
        document = copy.deepcopy(self._document)
        entries = document["tables"]
        parses = self._new_parses(pending, root)
        undo = _Undo()
        emptied: list[Path] = []
        try:
            changes = self._changes(pending, removed, parses, root)
            placed: list[tuple[Path, Path]] = []
            for change in changes:
                placed.extend(_apply(change, self._layout, root, undo))
            registry = changes[0]
            folder = resource_path(root, registry.url)
            first = folder / _FIRST_PART
            if registry.url.endswith("/") and not (
                first.exists() or any(final == first for _, final in placed)
            ):
                placed.extend(
                    _Parts(
                        "Registry", REGISTRY_SCHEMA, folder, None, undo, set(), first
                    ).close()
                )
            for hidden, final in placed:
                os.replace(hidden, final)
            for change in changes:
                self._listed(change, document, pending, undo)
                if change.converted and change.held is not None:
                    emptied.append(resource_path(root, change.held))
            moved: set[str] = set()
            for written in pending:
                for move in written.moved:
                    if move.old not in moved:
                        moved.add(move.old)
                        self._move(move, document, pending, undo)
            copied: set[str] = set()
            for written in pending:
                for carried in written.carried.values():
                    if carried.target in copied:
                        continue
                    copied.add(carried.target)
                    if carried.copied:
                        _copy_into(carried, root, undo)
                    if not any(
                        entry["type"] == carried.type
                        and entry["url"] == carried.entry["url"]
                        for entry in entries
                    ):
                        entries.append(dict(carried.entry))
            by_url = {entry["url"]: entry for entry in document["manifests"]}
            for written in pending:
                target = resource_path(root, written.url)
                undo.folder(target.parent)
                undo.keep(target)
                target.write_text(written.text, encoding="utf-8", newline="")
                entry = by_url[written.url]
                if {"size", "integrity"} & entry.keys():
                    # A manifest rewritten states its new bytes.
                    data = target.read_bytes()
                    entry["size"] = len(data)
                    entry["integrity"] = Integrity.of_bytes(data).to_dict()
            undo.folder(root)
            undo.keep(self._path)
            self._path.write_text(
                timetoshare.dumps(document), encoding="utf-8", newline=""
            )
            # The non-event rows are rewritten in the registry's parts holding
            # them, a new one in its first part: those parts alone may change.
            if folder.is_dir():
                loose = {part.path for part in registry.parts if part.loose}
                for file in table_files(folder):
                    if file == first or file in loose:
                        undo.keep(file)
            else:
                undo.keep(folder)
            # The parts it rolls over into are named from their bytes and
            # renamed straight into place: every file it leaves is new.
            before = set(folder.iterdir()) if folder.is_dir() else set()
            try:
                write_non_event_rows(
                    root,
                    max_bytes=(
                        self._layout.max_bytes
                        if isinstance(self._layout, Chunks)
                        else None
                    ),
                )
            finally:
                if folder.is_dir():
                    undo.created(set(folder.iterdir()) - before)
            problems = package_problems(self._path)
            if problems:
                problem = problems[0]
                row = "" if problem.row is None else f", row {problem.row}"
                raise ValueError(
                    f"The package check refuses the package written at "
                    f"'{self._path}': {problem.code} in '{problem.file}'{row}: "
                    f"{problem.message}; the package is restored as it was."
                )
        except BaseException:
            undo.restore()
            raise
        for left in emptied:
            if left.is_dir():
                try:
                    left.rmdir()
                except OSError:
                    pass
        self._document = document
        for written in pending:
            self._on_disk[written.url] = written.timelines
            bundle = written.bundle()
            if bundle is None:
                continue
            bundle.resources = list(written.resources)
            bundle._shared_tables = frozenset(
                resource.id
                for resource in written.resources
                if resource.type in _READ_TYPES and resource.id not in written.carried
            )
            bundle._carried_tables = {
                resource_id: root / carried.entry_path
                for resource_id, carried in written.carried.items()
            }
        self._pending.clear()
        self._staged = _Staged()
        self._unstage()

    def _held(self, kind: str, root: Path) -> tuple[str | None, list[_Part]]:
        """The URL of the package's local table of *kind* as ``package.yaml``
        lists it (None where it lists none), and its parts lying on disk, in
        file-name order, their index read."""
        held = self._local_entry(kind)
        if held is None:
            return None, []
        url = held[0]["url"]
        target = resource_path(root, url)
        lies = target.is_dir() if url.endswith("/") else target.is_file()
        return url, (
            [_Part.of(file, self._index(kind, file)) for file in table_files(target)]
            if lies
            else []
        )

    def _index(self, kind: str, file: Path) -> pa.Table:
        """The index of the part *file* of a table of *kind*
        (:func:`_read_index`), read once in a call of :meth:`write_bundle`:
        both the ID check and the write read it."""
        if self._indices is None:
            return _read_index(kind, file)
        key = file.resolve()
        index = self._indices.get(key)
        if index is None:
            index = self._indices[key] = _read_index(kind, file)
        return index

    def _changes(
        self,
        pending: Sequence[_Written],
        removed: frozenset[str],
        parses: pa.Table,
        root: Path,
    ) -> list[_Change]:
        """The tables a write of the bundles *pending* concerns, each with
        its parts, the rows it removes from them (of the timelines
        *removed*) and the rows it adds:
        the registry (its event rows of the timelines removed; the bundles'
        event rows), the Parse table (the parses new to the package,
        *parses*; never a parse removed), each pre-parsed table the
        registry's event rows removed or added locate (its rows of the
        events removed; the bundles' content of its kind) and the MatchClaim
        table (its rows of the MatchClaims belonging to a manifest written,
        by the timelines it held, :func:`_claims_of`; the bundles'
        MatchClaims), the registry first, then the Parse table, the
        pre-parsed tables in the order the bundles first hold their kinds,
        the MatchClaim table last. Where the write converts a pre-parsed
        table between a file and a folder, every event row of the registry
        locating it is relocated."""
        registry_url, registry_parts = self._held("Registry", root)
        for part in registry_parts:
            part.removed = np.asarray(
                pc.and_(
                    _rows_of(part.index, "timeline_id", removed),
                    pc.invert(_is_non_event(part.index)),
                ).to_numpy(zero_copy_only=False),
                dtype=bool,
            )
        gone = [part.index.filter(pa.array(part.removed)) for part in registry_parts]
        removed_ids = _joined([_strings_of(rows, "id") for rows in gone], pa.string())
        added = _Added(
            "Registry",
            [
                (f"the manifest {written.url!r}", written.rows)
                for written in pending
                if written.rows.num_rows
            ],
            REGISTRY_SCHEMA,
        )
        # The pre-parsed tables concerned: the bundles' kinds, then those the
        # rows removed locate.
        kinds = list(
            dict.fromkeys(kind for written in pending for kind in written.contents)
        )
        located = {
            path
            for rows in gone
            for location in distinct_strings(_strings_of(rows, "location"))
            if (path := _url_path(location)) is not None
        }
        for entry in self._document["tables"]:
            if entry["type"] in _OWN_TYPES or entry["type"] in kinds:
                continue
            if _entry_path(entry) in located:
                kinds.append(entry["type"])
        relocations: dict[str, str] = {}
        held_locations = [
            location
            for part in registry_parts
            for location in distinct_strings(
                _strings_of(part.index, "location").filter(
                    pc.invert(_is_non_event(part.index))
                )
            )
        ]
        for kind in kinds:
            held = self._local_entry(kind)
            url = self._url(kind)
            if held is None or held[0]["url"] == url:
                continue
            for location in held_locations:
                if _url_path(location) == held[1]:
                    relocations[location] = url
        changes = [
            _Change(
                "Registry",
                self._url("Registry"),
                registry_url,
                registry_parts,
                added,
                relocations=relocations,
            )
        ]
        parse_url, parse_parts = self._held("Parse", root)
        if parse_url is not None or parses.num_rows:
            changes.append(
                _Change(
                    "Parse",
                    self._url("Parse"),
                    parse_url,
                    parse_parts,
                    _Added(
                        "Parse",
                        [("the manifests written", _Held(parses))],
                        PARSE_SCHEMA,
                    ),
                )
            )
        for kind in kinds:
            url, parts = self._held(kind, root)
            for part in parts:
                part.removed = np.asarray(
                    _filled(
                        pc.is_in(_strings_of(part.index, "id"), value_set=removed_ids),
                        pa.scalar(False),
                    ).to_numpy(zero_copy_only=False),
                    dtype=bool,
                )
            contents = [
                (f"the manifest {written.url!r}", written.contents[kind])
                for written in pending
                if kind in written.contents
            ]
            changes.append(
                _Change(
                    kind,
                    self._url(kind),
                    url,
                    parts,
                    _Added(kind, contents, pre_parsed_schema(kind)),
                )
            )
        claim_url, claim_parts = self._held("MatchClaim", root)
        for part in claim_parts:
            part.removed = np.asarray(
                _claims_of(
                    part.index, [written.removed for written in pending]
                ).to_numpy(zero_copy_only=False),
                dtype=bool,
            )
        claims = [
            (f"the manifest {written.url!r}", written.claims)
            for written in pending
            if written.claims is not None
        ]
        if claims or any(part.removed.any() for part in claim_parts):
            changes.append(
                _Change(
                    "MatchClaim",
                    self._url("MatchClaim"),
                    claim_url,
                    claim_parts,
                    _Added("MatchClaim", claims, MATCH_CLAIM_SCHEMA),
                )
            )
        return changes

    def _listed(
        self,
        change: _Change,
        document: dict[str, Any],
        pending: Sequence[_Written],
        undo: _Undo,
    ) -> None:
        """List the table *change* writes in *document* where it lies once
        written, every file changed recorded in *undo*: a table moved
        between a file and a folder has its entry replaced, in its place,
        by one naming where it lies (a folder created where it holds no
        part), and every manifest lying in the package that the write does
        not write (*pending* are) naming it rewritten to name it there
        (:meth:`_renamed`); a table listed nowhere yet is listed last where
        it lies on disk (the registry always: its non-event rows are written
        into it)."""
        assert self._path is not None
        entries = document["tables"]
        root = self._path.parent
        target = resource_path(root, change.url)
        entry = {
            "type": change.kind,
            "url": change.url,
            "media_type": PARQUET_MEDIA_TYPE,
        }
        if change.held is None:
            lies = target.is_dir() if change.url.endswith("/") else target.is_file()
            if lies or change.kind == "Registry":
                entries.append(entry)
            return
        if not change.converted:
            return
        index = next(
            at
            for at, listed in enumerate(entries)
            if listed["type"] == change.kind and listed["url"] == change.held
        )
        entries[index] = entry
        if change.url.endswith("/"):
            undo.folder(target)
        if change.kind in _READ_TYPES:
            old = _url_path(change.held)
            assert old is not None
            self._renamed(document, pending, change.kind, old, change.url, undo)

    def _renamed(
        self,
        document: dict[str, Any],
        pending: Sequence[_Written],
        kind: str,
        old: str,
        url: str,
        undo: _Undo,
    ) -> None:
        """Rewrite every manifest lying in the package that the write does
        not write (*pending* are) whose resources of *kind* name the table at
        *old* (a path from the package's root) to name *url* (from the root)
        instead, in the file form it was read in, every file changed
        recorded in *undo*; such a resource states no size and no digest
        (a folder has none, and a file rewritten has others), and a
        manifest's entry stating its bytes states its new ones."""
        assert self._path is not None
        root = self._path.parent
        written = {w.url for w in pending}
        for listed in document["manifests"]:
            if listed["url"] in written:
                continue
            path = resource_path(root, listed["url"])
            if not path.is_file():
                continue
            text = path.read_text(encoding="utf-8")
            manifest = loads(text)
            directory = posixpath.dirname(listed["url"]) or "."
            changed = False
            for resource in manifest.get("resources") or ():
                named = resource.get("url")
                if resource.get("type") != kind or not isinstance(named, str):
                    continue
                parts = urlsplit(named)
                if parts.scheme or parts.netloc:
                    continue
                if (
                    posixpath.normpath(posixpath.join(directory, unquote(parts.path)))
                    != old
                ):
                    continue
                resource["url"] = _relative_url(url, directory)
                resource.pop("size", None)
                resource.pop("integrity", None)
                changed = True
            if not changed:
                continue
            undo.keep(path)
            path.write_text(
                timetoshare.dumps_file(manifest, timetoshare.file_form(text)),
                encoding="utf-8",
                newline="",
            )
            if {"size", "integrity"} & listed.keys():
                data = path.read_bytes()
                listed["size"] = len(data)
                listed["integrity"] = Integrity.of_bytes(data).to_dict()

    def _move(
        self,
        move: _Move,
        document: dict[str, Any],
        pending: Sequence[_Written],
        undo: _Undo,
    ) -> None:
        """Move the single file a type is listed as into the type's folder,
        every file changed recorded in *undo*: the file renamed there, its
        entry in *document* replaced, in its place, by the folder's, and
        every manifest lying in the package that the write does not write
        (*pending* are) rewritten with its resources naming the file naming
        the folder instead (:meth:`_renamed`)."""
        assert self._path is not None
        root = self._path.parent
        old, new = root / move.old, root / move.copy.target
        if old.resolve() != new.resolve():
            undo.folder(new.parent)
            undo.keep(old)
            undo.keep(new)
            os.replace(old, new)
        entries = document["tables"]
        index = next(
            i
            for i, entry in enumerate(entries)
            if entry["type"] == move.type and entry["url"] == move.url
        )
        folder = dict(move.copy.entry)
        if any(
            entry["type"] == move.type and entry["url"] == folder["url"]
            for entry in entries
        ):
            del entries[index]
        else:
            entries[index] = folder
        self._renamed(document, pending, move.type, move.old, folder["url"], undo)

    def _new_parses(self, pending: Sequence[_Written], root: Path) -> pa.Table:
        """The parses the bundles *pending* name that the package holds
        none of, as a Parse table (stating its type), each source written
        from the package's root (:func:`_source_written`); a parse the
        package holds under its ID, of the same content but its date and
        log, is that parse: one the package holds on disk is not written
        again; of one two bundles name, the first's is written with the
        log of the next where it has none (:func:`_held_with_log`). A log
        column no parse fills is left out
        (:func:`~timetoalign.storage.registry.parse_table`).

        Raises:
            ValueError: If a parse is held, on disk or by another
                bundle, under its ID with other content (its date and log
                aside),
                naming it; nothing is written then.

        Warns:
            UserWarning: Once, naming each source written as its ``file:``
                URI (:func:`_warn_local_sources`).
        """
        held: dict[str, Parse] = {}
        entry = self._local_entry("Parse")
        if entry is not None:
            target = resource_path(root, entry[0]["url"])
            if target.exists():
                for row in read_table(target, type="Parse").to_pylist():
                    held.setdefault(row["id"], Parse.from_row(row))
        new: dict[str, Parse] = {}
        pairs = [
            (written, parse, _parse_written(parse, root, written.published))
            for written in pending
            for parse in written.parses
        ]
        for written, _, parse in pairs:
            known = held.get(parse.id) or new.get(parse.id)
            if known is None:
                new[parse.id] = parse
            elif _without_run_columns(known) == _without_run_columns(parse):
                if parse.id in new:
                    new[parse.id] = _held_with_log(known, parse)
            else:
                raise ValueError(
                    f"The parse {quote_id(parse.id)} of the manifest "
                    f"{written.url!r} cannot join the package: the package "
                    f"holds a parse of that ID of other content; "
                    f"nothing is written."
                )
        _warn_local_sources(((bundled, parse) for _, bundled, parse in pairs), root)
        table = parse_table(list(new.values()))
        return table.replace_schema_metadata({TYPE_METADATA_KEY: "Parse"})


def _flat(array: Any) -> pa.Array:
    """*array* as one array, its chunks joined."""
    return array.combine_chunks() if isinstance(array, pa.ChunkedArray) else array


def _is_non_event(rows: pa.Table) -> pa.Array:
    """Row for row, whether a registry row is a non-event row (its ``kind``
    one of the registry's non-event kinds)."""
    return _filled(
        pc.is_in(rows.column("kind"), value_set=pa.array(NON_EVENT_KINDS, pa.string())),
        pa.scalar(False),
    )


def _content_digest(path: Path) -> str:
    """The SHA-256 digest of a file's bytes, or of a folder's files: each
    file under it, in sorted order, its path from the folder and its
    bytes."""
    digest = hashlib.sha256()
    if path.is_file():
        digest.update(path.read_bytes())
        return digest.hexdigest()
    for file in sorted(item for item in path.rglob("*") if item.is_file()):
        name = file.relative_to(path).as_posix().encode("utf-8")
        data = file.read_bytes()
        for part in (name, data):
            digest.update(len(part).to_bytes(8, "big"))
            digest.update(part)
    return digest.hexdigest()


def _entry_path(entry: Mapping[str, Any]) -> str | None:
    """The path from the package's root of the local table *entry* names (a
    folder's without its closing ``/``), None for an external entry (an
    absolute URI) or one leading outside the package."""
    return _url_path(entry["url"])


def _url_path(url: str) -> str | None:
    """The path from the package's root that *url*, relative to it, names (a
    folder's without its closing ``/``), None for an absolute URI or a URL
    leading outside the package.

    Examples:
        >>> _url_path("tables/Note/"), _url_path("./registry.parquet")
        ('tables/Note', 'registry.parquet')
        >>> _url_path("https://example.org/t.parquet") is None
        True
    """
    parts = urlsplit(url)
    if parts.scheme or parts.netloc or parts.query or not parts.path:
        return None
    path = posixpath.normpath(unquote(parts.path))
    if path.startswith(("/", "../")) or path in (".", ".."):
        return None
    return path


def _copy_into(carried: _Copy, root: Path, undo: _Undo) -> None:
    """Copy the table *carried* into the package lying at *root*, every file
    and folder created recorded in *undo*.

    Raises:
        ValueError: If a file or folder lies at its place already (one
            written there since the bundle was staged).
    """
    target = root / carried.target
    if target.exists():
        raise ValueError(
            f"'{target}' lies in the package already: the {carried.type} table "
            f"'{carried.source}' carried by a manifest cannot be copied there; "
            f"nothing is written."
        )
    if not carried.folder:
        undo.folder(target.parent)
        undo.keep(target)
        shutil.copyfile(carried.source, target)
        return
    undo.folder(target)
    for item in sorted(carried.source.rglob("*")):
        place = target / item.relative_to(carried.source)
        if item.is_dir():
            undo.folder(place)
        else:
            undo.folder(place.parent)
            undo.keep(place)
            shutil.copyfile(item, place)


# endregion


# region Resolving


def _local_path(target: str | os.PathLike[str]) -> Path:
    """The local path a manifest or package root *target* names: a path, or
    a ``file:`` URL.

    Raises:
        ValueError: If *target* is a URL of another scheme.
    """
    if isinstance(target, str):
        parts = urlsplit(target)
        if parts.scheme == "file":
            if parts.netloc not in ("", "localhost"):
                raise ValueError(
                    f"{target!r} names a file on the host {parts.netloc!r}; "
                    f"resolve reads local files"
                )
            return Path(url2pathname(parts.path))
        if parts.scheme and len(parts.scheme) > 1:
            raise ValueError(
                f"{target!r} is a {parts.scheme}: URL; resolve reads a local "
                f"manifest or package root, a path or a file: URL"
            )
    return Path(target)


#: The element kinds :func:`_resolve` answers with a library object; every
#: other element is answered with its object in the manifest.
_ELEMENT_OBJECTS = frozenset({"Manifest", "Timeline", "Group", "Resource", "Region"})


def _element(
    bundle: AlignmentBundle, manifest: Mapping[str, Any], kind: str, row: Any, id: str
) -> Any:
    """The element *id* of *kind* of the manifest *bundle* was read from."""
    if kind == "Manifest":
        return bundle
    if kind == "Timeline":
        return bundle.get_timeline(id)
    if kind == "Group":
        return bundle.groups[id]
    if kind == "Resource":
        return next(resource for resource in bundle.resources if resource.id == id)
    if kind == "Region":
        holder = None if row is None else row.get("timeline_id")
        if holder is not None:
            return bundle.get_timeline(holder).get_region(id)
    for identifier, path in manifest_ids(manifest):
        if identifier == id:
            element: Any = manifest
            for step in path[:-1]:
                element = element[step]
            return element
    raise KeyError(f"The manifest holds no element {quote_id(id)}.")


def _event_scalar(row: Mapping[str, Any], content: Mapping[str, Any] | None) -> Any:
    """The event of a registry row (in the package form) and its pre-parsed
    content, as its scalar: positions on the axis of its timeline's root, as
    the registry states them."""
    from timetoalign import core

    kind = row["kind"]
    scalar = getattr(core, kind, None)
    if not (isinstance(scalar, type) and issubclass(scalar, core.Event)):
        scalar = core.Event
    memory = registry_rows_in_memory(
        pa.Table.from_pylist([dict(row)], schema=REGISTRY_SCHEMA), "the registry"
    ).to_pylist()[0]
    values: dict[str, Any] = {**(content or {}), **memory}
    if issubclass(scalar, core.Projection):
        # A Projection reads coordinate cells, which name their own axis.
        for name in ("start", "duration"):
            if values.get(name) is not None:
                values[name] = {
                    **values[name],
                    "unit": row["unit"],
                    "number_type": row["number_type"],
                }
        return core.Projection.from_row(values)
    return scalar.from_row(values, unit=row["unit"], number_type=row["number_type"])


def _resolve(target: str | os.PathLike[str], id: str) -> list[Any]:
    """Implement :func:`timetoalign.alignment.resolve`."""
    from timetoalign.alignment.bundle import AlignmentBundle

    path = _local_path(target)
    found = timetoshare_resolve(path, id)
    bare = timetoshare.ids.from_file_id(id) if id.startswith("#") else id
    root = path if path.is_dir() else _package_root(path)[0]
    bundles: dict[str, tuple[AlignmentBundle, Mapping[str, Any]]] = {}

    def bundle_at(location: str) -> tuple[AlignmentBundle, Mapping[str, Any]]:
        if location not in bundles:
            file = resource_path(root, location)
            manifest = timetoshare.with_bare_ids(
                loads(file.read_text(encoding="utf-8"))
            )
            bundles[location] = (AlignmentBundle.from_file(file), manifest)
        return bundles[location]

    answers: list[Any] = []
    for resolution in found:
        kind, location, row = resolution.kind, resolution.location, resolution.row
        if kind in ELEMENT_KINDS:
            bundle, manifest = bundle_at(resolution.manifest or location or "")
            answers.append(_element(bundle, manifest, kind, row, bare))
            continue
        assert row is not None
        if kind == "MatchClaim":
            table = read_table(
                resource_path(root, str(location)), ids=[bare], type="MatchClaim"
            )
            answers.extend(MatchClaimField.from_package_table(table).to_claims())
        elif kind == "Parse":
            table = read_table(
                resource_path(root, str(location)), ids=[bare], type="Parse"
            )
            answers.extend(
                _parse_read(Parse.from_row(item), root) for item in table.to_pylist()
            )
        else:
            content = None
            where = None if location is None else _location_path(root, location)
            if where is not None:
                table = read_table(where, ids=[bare], type=kind)
                if table.num_rows:
                    table = content_in_memory(
                        table,
                        TimeUnit(row["unit"]),
                        NumberType[row["number_type"]],
                        f"{kind} table '{where.name}'",
                    )
                    content = {
                        key: value
                        for key, value in table.to_pylist()[0].items()
                        if key != "id"
                    }
            answers.append(_event_scalar(row, content))
    return answers


# endregion
