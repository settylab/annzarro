"""Whether the words of a message may send the reader to the Refresh dataset button.

``annzarro/core`` builds three notices that end "... then Refresh dataset". The core must not import the server, so the
server hands this module a reader (:func:`set_reader`, installed by server/refresh_policy.py) that says whether the
requester of the request being answered has that button (``dataset.refresh``); the builders ask :func:`offered`. With no
reader, or outside a request (the command line, a headless export, a test), it is True, the wording the notices always had.
The reader runs only when a notice is built, not on every request.
"""
from typing import Callable, Optional

_reader: Optional[Callable[[], bool]] = None


def set_reader(reader: Optional[Callable[[], bool]]) -> None:
    """Install the server's reader (``None`` removes it)."""
    global _reader
    _reader = reader


def offered() -> bool:
    """Whether a notice may tell the reader to use the Refresh dataset button."""
    if _reader is None:
        return True
    try:
        return bool(_reader())
    except Exception:           # a notice's wording is not worth a failed request
        return True
