"""The messages given while one source file is read: the log of its parse.

A loader reads each source inside :func:`source_log`, which collects, in
the order given, every record logged on the ``timetoalign`` logger tree
by the reading thread (``INFO`` and above, whatever level the loggers
are set to) and every warning issued in the span. Nothing a user sees
changes but the moment a warning is shown: records reach the handlers
they reached before, at the levels that let them through before, and
each warning is issued again, from the place it was issued, when the
outermost span ends, under the filters in force before it (a filter
turning it into an error raises then).
"""

from __future__ import annotations

import logging
import sys
import threading
import warnings
from collections.abc import Iterator
from contextlib import contextmanager
from types import ModuleType
from typing import Any

__all__ = ["format_log", "source_log"]

#: The logger tree whose records a source's log collects.
LOGGER_NAME = "timetoalign"

#: The lowest level a source's log collects.
LOG_LEVEL = logging.INFO


def format_log(lines: list[str]) -> str | None:
    """The log of *lines*: one message per line, None where there are none.

    A message spanning lines continues on lines indented by two spaces,
    so every line not indented starts a message.
    """
    if not lines:
        return None
    return "\n".join(line.replace("\n", "\n  ") for line in lines)


class _Capture:
    """The one installation shared by every span open in the process.

    The first span to open takes over the ``timetoalign`` logger (its
    level lowered to collect ``INFO``, its handlers and propagation
    replaced by a dispatcher that collects and passes on) and the
    warnings machinery (every warning shown to a collector); the last to
    close puts both back and issues the warnings again.
    """

    def __init__(self) -> None:
        self.lock = threading.RLock()
        self.spans: dict[int, list[list[str]]] = {}
        self.depth = 0
        self.pending: list[warnings.WarningMessage] = []
        self.saved: dict[str, Any] = {}
        self.catcher: warnings.catch_warnings | None = None

    # region Installation

    def open(self) -> list[str]:
        """Open a span for the calling thread; its lines fill the list returned."""
        lines: list[str] = []
        with self.lock:
            if self.depth == 0:
                self._install()
            self.depth += 1
            self.spans.setdefault(threading.get_ident(), []).append(lines)
        return lines

    def close(self, lines: list[str], *, reissue: bool) -> None:
        """Close the span collecting *lines*; the last one restores and reissues.

        With *reissue* False (the reading raised), a warning that a
        filter turns into an error does not replace the reading's error.
        """
        with self.lock:
            stack = self.spans[threading.get_ident()]
            stack.remove(lines)
            if not stack:
                del self.spans[threading.get_ident()]
            self.depth -= 1
            if self.depth:
                return
            pending, self.pending = self.pending, []
            self._uninstall()
        for message in pending:
            if reissue:
                _reissue(message)
            else:
                try:
                    _reissue(message)
                except Warning:
                    pass

    def _install(self) -> None:
        logger = logging.getLogger(LOGGER_NAME)
        self.saved = {
            "level": logger.level,
            "effective": logger.getEffectiveLevel(),
            "handlers": list(logger.handlers),
            "propagate": logger.propagate,
        }
        logger.handlers = [_Dispatcher(self)]
        logger.propagate = False
        logger.setLevel(min(self.saved["effective"], LOG_LEVEL))
        self.catcher = warnings.catch_warnings()
        self.catcher.__enter__()
        warnings.simplefilter("always")
        warnings.showwarning = self._show

    def _uninstall(self) -> None:
        logger = logging.getLogger(LOGGER_NAME)
        logger.handlers = self.saved["handlers"]
        logger.propagate = self.saved["propagate"]
        logger.setLevel(self.saved["level"])
        if self.catcher is not None:
            self.catcher.__exit__(None, None, None)
            self.catcher = None

    # endregion

    # region Collecting

    def collect(self, line: str) -> None:
        """Add *line* to every span the calling thread has open."""
        for lines in self.spans.get(threading.get_ident(), ()):
            lines.append(line)

    def _show(
        self,
        message: Warning | str,
        category: type[Warning],
        filename: str,
        lineno: int,
        file: Any = None,
        line: str | None = None,
    ) -> None:
        """Collect a warning issued in a span and keep it to issue again."""
        with self.lock:
            self.collect(f"{category.__name__}: {message}")
            self.pending.append(
                warnings.WarningMessage(message, category, filename, lineno, file, line)
            )

    def dispatch(self, record: logging.LogRecord) -> None:
        """Collect *record* for its thread's spans and pass it on as before."""
        if record.levelno >= LOG_LEVEL:
            with self.lock:
                for lines in self.spans.get(record.thread or 0, ()):
                    lines.append(f"{record.levelname}: {record.getMessage()}")
        if not self._passed_before(record):
            return
        found = 0
        for handler in self.saved["handlers"]:
            found += 1
            if record.levelno >= handler.level:
                handler.handle(record)
        logger: logging.Logger | None = (
            logging.getLogger(LOGGER_NAME).parent if self.saved["propagate"] else None
        )
        while logger is not None:
            for handler in logger.handlers:
                found += 1
                if record.levelno >= handler.level:
                    handler.handle(record)
            logger = logger.parent if logger.propagate else None
        last = logging.lastResort
        if not found and last is not None and record.levelno >= last.level:
            last.handle(record)

    def _passed_before(self, record: logging.LogRecord) -> bool:
        """Whether *record* would have been logged with the levels as set before.

        A logger below ``timetoalign`` with a level of its own let it
        through already; else the level ``timetoalign`` had decides.
        """
        name = record.name
        while name and name != LOGGER_NAME:
            if logging.getLogger(name).level != logging.NOTSET:
                return True
            name = name.rpartition(".")[0]
        return record.levelno >= self.saved["effective"]

    # endregion


class _Dispatcher(logging.Handler):
    """The handler of the ``timetoalign`` logger while a span is open."""

    def __init__(self, capture: _Capture) -> None:
        super().__init__(logging.NOTSET)
        self._capture = capture

    def handle(self, record: logging.LogRecord) -> bool:  # type: ignore[override]
        """Hand *record* to the capture, without this handler's lock."""
        self._capture.dispatch(record)
        return True

    def emit(self, record: logging.LogRecord) -> None:
        """Unused: :meth:`handle` does the work."""
        self._capture.dispatch(record)


_CAPTURE = _Capture()


def _module_of(filename: str) -> ModuleType | None:
    """The loaded module whose file is *filename*, if one is."""
    for module in list(sys.modules.values()):
        if getattr(module, "__file__", None) == filename:
            return module
    return None


def _reissue(message: warnings.WarningMessage) -> None:
    """Issue *message* again from where it was issued, under the filters now in force.

    The registry of the module it came from decides, as it would have,
    whether a warning already shown there is shown again.
    """
    module = _module_of(message.filename)
    registry = (
        module.__dict__.setdefault("__warningregistry__", {})
        if module is not None
        else None
    )
    warnings.warn_explicit(
        message.message,
        message.category,
        message.filename,
        message.lineno,
        module=None if module is None else module.__name__,
        registry=registry,
    )


@contextmanager
def source_log() -> Iterator[list[str]]:
    """Collect the messages given in the block, one line each, in order.

    A record logged on the ``timetoalign`` logger tree by the calling
    thread at ``INFO`` or above is collected as ``LEVEL: message``, a
    warning issued in the block as ``Category: message``. Spans nest: an
    inner span's messages are an outer span's too.

    Yields:
        The list the lines are added to; complete when the block ends.
    """
    lines = _CAPTURE.open()
    raised = True
    try:
        yield lines
        raised = False
    finally:
        _CAPTURE.close(lines, reissue=not raised)
