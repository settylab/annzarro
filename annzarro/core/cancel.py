"""Stop work for a client that has gone: a per-request probe and the checkpoints that ask it.

A data request reads, encodes and compresses for as long as it takes, whether or not the browser
is still there. The web client aborts every fetch a newer choice supersedes, and that frees the
browser's connection and nothing on the server. The server installs a probe for the request
(``set_probe``, from ``server/client_gone.py``: a ``() -> bool`` that is true once the client's
connection is closed), and the read loops call ``checkpoint`` between blocks.

``ClientGone`` is a ``BaseException`` on purpose. Readers wrap failures in ``except Exception``
(``StoreReadError``, "column unreadable, serve ``[]``"), and a client that left is not a failure
to report or to hide: an ``Exception`` would be swallowed, turned into a 500 or cached as an
empty column. A ``BaseException`` passes through those handlers; ``finally`` and ``with`` blocks
(read budgets, locks) still release. ``server/client_gone.py`` answers it at the edge of the app.

Like ``read_guard._owner`` and ``remote._deadline`` the probe is a ContextVar: it belongs to the
request thread. Work handed to a pool thread does not see it, so a loop that fans out checks in
the submitting thread.

Without a probe nothing is ever gone, which is also the setting for scripts, tests and every
route the server does not probe.
"""

import time
from contextvars import ContextVar
from typing import Callable, Optional

#: Seconds between two asks of the probe: a probe is a system call, a checkpoint a loop turn.
PROBE_INTERVAL_S = 0.02


class ClientGone(BaseException):
    """The client of this request has closed its connection; ``stage`` says where the work stopped."""

    def __init__(self, stage: str = ""):
        super().__init__(stage)
        self.stage = stage


class Watch:
    """A probe with its rate limit and its memory: ``gone()`` asks at most every PROBE_INTERVAL_S and stays True
    once it has been. A probe that raises means "not gone"."""

    __slots__ = ("ask", "next_at", "_gone")

    def __init__(self, ask: Callable[[], bool]):
        self.ask = ask
        self.next_at = 0.0
        self._gone = False

    def gone(self) -> bool:
        if self._gone:
            return True
        now = time.monotonic()
        if now < self.next_at:
            return False
        self.next_at = now + PROBE_INTERVAL_S
        try:
            self._gone = bool(self.ask())
        except Exception:
            self._gone = False
        return self._gone


_probe: ContextVar[Optional[Watch]] = ContextVar("annzarro_client_probe", default=None)


def set_probe(ask: Optional[Callable[[], bool]]) -> None:
    """Start (or, with None, clear) this thread's probe. The server sets it at the start of every request
    and clears it at the end, since gthread workers reuse their threads."""
    _probe.set(None if ask is None else Watch(ask))


def gone() -> bool:
    """True once the client of this request has left. False without a probe."""
    watch = _probe.get()
    return watch is not None and watch.gone()


def checkpoint(stage: str) -> None:
    """Raise ClientGone(stage) when the client has left; otherwise return at once."""
    if gone():
        raise ClientGone(stage)
