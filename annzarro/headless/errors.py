"""The failures of ``annzarro export``, each with the exit code the command ends with.

``ExportError`` is what a user can act on; the message says what to do. The subclasses say which kind, so the
command (and a caller of the Python API) can tell a bad input from a missing browser from a timeout.
"""

from __future__ import annotations

from annzarro.headless.browsers import NoBrowserError as _NoBrowser

__all__ = ["ExportError", "InputError", "NoBrowserError", "ExportTimeout", "EXIT_INPUT", "EXIT_PANELS_FAILED",
           "EXIT_BROWSER", "EXIT_TIMEOUT"]

EXIT_PANELS_FAILED = 1   # some selected panel failed (the others are written); not an exception
EXIT_INPUT = 2           # the input cannot be used: no such dataset, set or panel; other cells without the switch
EXIT_BROWSER = 3         # no browser, or it did not start
EXIT_TIMEOUT = 4         # a deadline passed


class ExportError(RuntimeError):
    """A failure the user can act on; the message says what to do. ``exit_code`` is the command's."""

    exit_code = EXIT_INPUT


class InputError(ExportError):
    """The input cannot be used: no such dataset, set or panel, an ambiguous name, an unreadable file or address."""

    exit_code = EXIT_INPUT


class NoBrowserError(ExportError, _NoBrowser):
    """No browser was found, or the one chosen did not start."""

    exit_code = EXIT_BROWSER


class ExportTimeout(ExportError):
    """A deadline passed; the browser was stopped."""

    exit_code = EXIT_TIMEOUT
