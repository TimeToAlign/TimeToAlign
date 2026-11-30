"""The messages given while one source file is read: the log of its parse.

A loader reads each source inside :func:`source_log`. While the span is
open, a handler on the ``timetoalign`` logger collects the records the
loggers of that tree give at ``INFO`` and above in the reading thread,
in the order given. The handler is added when the span opens and that
same handler is removed when it closes, also where the reading raises;
the loggers' levels and their other handlers are left as they are, so a
record reaches a source's log only where its logger lets it through
(the default levels let ``WARNING`` and above through).

The library's own messages about the source being read are recorded
whatever the levels and filters: :func:`warn_for_source` in place of a
``warnings.warn`` call (the warning itself unchanged), :func:`log_for_source`
in place of a logger call, :func:`note_for_source` beside a warning given
another way. Warnings are not intercepted: one issued by another package
(music21's ``MusicXMLWarning``, say) reaches no log, and every warning is
shown, raised or ignored as the filters in force decide. Intercepting
them is not done because the ``warnings`` module offers no hook at the
point a warning is issued: ``showwarning`` sees only the warnings the
filters let through, once per place under the ``"default"`` action, so a
log built from it would depend on the filters and on what the process
read before; ``catch_warnings`` replaces the filters and registries of
every thread for its duration.

Spans nest: an inner span's messages are an outer span's too. A message
repeated within one span is one line, ``(N times)`` appended where it
was given more than once. A record logged where ``logging.logThreads``
is False names no thread and reaches no log.

A span's handler is no handler for the user: where the record's logger
chain holds no other handler, the record goes to ``logging.lastResort``,
as it would without the span (once, however many spans are open).
"""

from __future__ import annotations

import logging
import os
import sys
import threading
import warnings
from collections.abc import Generator
from contextlib import contextmanager

from timetoalign.storage.registry import log_text, merge_log_counts

__all__ = [
    "SourceLog",
    "log_for_source",
    "note_for_source",
    "source_log",
    "warn_for_source",
]

#: The logger tree whose records a source's log collects.
LOGGER_NAME = "timetoalign"

#: The lowest level a source's log collects.
LOG_LEVEL = logging.INFO

#: This library's folder: a warning given at the caller names no frame in it.
_LIBRARY = os.path.dirname(os.path.dirname(os.path.abspath(__file__))) + os.sep


class SourceLog:
    """The messages collected while one source is read, one line each."""

    def __init__(self) -> None:
        self._counts: dict[str, int] = {}

    def add(self, line: str) -> None:
        """Add *line*; a line given before counts once more."""
        self._counts[line] = self._counts.get(line, 0) + 1

    def merge(self, other: SourceLog) -> None:
        """Add *other*'s messages, each counted the times the log giving it more gave it.

        Merging the log of a second reading giving the same messages
        changes nothing (:func:`~timetoalign.storage.registry.merge_log_counts`).
        """
        self._counts = merge_log_counts(self._counts, other._counts)

    def text(self) -> str | None:
        """The log: one message per line in the order first given, None where none.

        A message given *N* times ends with `` (N times)``. A message
        spanning lines continues on lines indented by two spaces, so every
        line not indented starts a message
        (:func:`~timetoalign.storage.registry.log_text`).
        """
        return log_text(self._counts)


class _SpanHandler(logging.Handler):
    """The handler collecting one span's records: its thread's, at ``INFO`` and above."""

    def __init__(self, log: SourceLog) -> None:
        super().__init__(LOG_LEVEL)
        self._log = log
        self._thread = threading.get_ident()

    def emit(self, record: logging.LogRecord) -> None:
        """Add *record* to the span's log where its thread read the source.

        Where no handler but the spans' own is on the record's logger
        chain, the first span handler passes the record on to
        ``logging.lastResort``, which the spans' handlers would otherwise
        keep from firing.
        """
        try:
            if record.thread == self._thread and not _OPEN.noting:
                self._log.add(f"{record.levelname}: {record.getMessage()}")
            last = logging.lastResort
            if (
                last is not None
                and record.levelno >= last.level
                and self._passes_on(record)
            ):
                last.handle(record)
        except Exception:
            self.handleError(record)

    def _passes_on(self, record: logging.LogRecord) -> bool:
        """Whether this handler gives *record* to ``logging.lastResort``.

        True where this is the first span handler on the library's logger
        and the record's logger chain, walked as ``Logger.callHandlers``
        walks it, holds no other handler.
        """
        first = next(
            (
                h
                for h in logging.getLogger(LOGGER_NAME).handlers
                if isinstance(h, _SpanHandler)
            ),
            None,
        )
        if first is not self:
            return False
        logger: logging.Logger | None = logging.getLogger(record.name)
        while logger is not None:
            if any(not isinstance(h, _SpanHandler) for h in logger.handlers):
                return False
            logger = logger.parent if logger.propagate else None
        return True


class _OpenSpans(threading.local):
    """The logs of the spans the calling thread has open, innermost last.

    ``noting`` is True while :func:`log_for_source` logs a message it
    has noted already, so that the spans' handlers do not add it twice.
    """

    def __init__(self) -> None:
        self.logs: list[SourceLog] = []
        self.noting = False


_OPEN = _OpenSpans()


def note_for_source(message: object, label: str) -> None:
    """Add ``label: message`` to the log of every span the calling thread has open.

    Nothing outside a span. The library calls this beside a warning about
    the source being read that it gives otherwise than through
    :func:`warn_for_source` (*label* the warning's category name), so that
    the message reaches the log whatever the warning filters do with it.
    """
    for log in _OPEN.logs:
        log.add(f"{label}: {message}")


def warn_for_source(
    message: str,
    category: type[Warning] = UserWarning,
    stacklevel: int | None = 1,
    *,
    logged: str | None = None,
) -> None:
    """Warn *message*, and note it for the source being read.

    The warning is ``warnings.warn(message, category, stacklevel)`` as
    called where this is called (*stacklevel* counts from there; None
    names the first frame outside this library, the line of the user's
    code that led to it); the log of every span the calling thread has
    open holds ``Category: logged`` (*logged* defaulting to *message*)
    whatever the filters do with the warning. A message naming the file
    it is about passes *logged* without the name: the parse names the
    file.
    """
    note_for_source(message if logged is None else logged, category.__name__)
    if stacklevel is None:
        frame, stacklevel = sys._getframe(1), 1
        while frame.f_back is not None and frame.f_code.co_filename.startswith(
            _LIBRARY
        ):
            frame, stacklevel = frame.f_back, stacklevel + 1
    warnings.warn(message, category, stacklevel=stacklevel + 1)


def log_for_source(logger: logging.Logger, level: int, message: str) -> None:
    """Log *message* on *logger* at *level*, and note it for the source being read.

    The record reaches the handlers the logger's level lets it reach;
    the source's log holds it (``LEVEL: message``) whatever that level.
    """
    note_for_source(message, logging.getLevelName(level))
    noting, _OPEN.noting = _OPEN.noting, True
    try:
        logger.log(level, message)
    finally:
        _OPEN.noting = noting


@contextmanager
def source_log() -> Generator[SourceLog, None, None]:
    """Collect the messages given in the block for the source read in it.

    Yields:
        A new log the messages are added to; complete when the block ends.
    """
    log = SourceLog()
    handler = _SpanHandler(log)
    logger = logging.getLogger(LOGGER_NAME)
    logger.addHandler(handler)
    _OPEN.logs.append(log)
    try:
        yield log
    finally:
        # Both by identity: logging.Handler defines no equality.
        logger.removeHandler(handler)
        logs = _OPEN.logs
        del logs[next(i for i in range(len(logs) - 1, -1, -1) if logs[i] is log)]
