"""Stop a server that nobody uses (``server.idle_stop_min``, ``annzarro start --idle-stop MINUTES``).

``annzarro panel-sets open --start`` starts a server without sign-in for one dataset; this is what ends it. The clock
is the time of the last request, set when the server starts and by every request except the health probe (a monitor,
or ``open`` looking for a server, must not keep it alive). ``0`` (the default) starts no clock and no thread.
"""
from __future__ import annotations

import logging
import os
import threading
import time
from typing import Callable, Optional

logger = logging.getLogger(__name__)

HEALTH_PATH = "/api/v1/health"
#: Seconds after the stop request before the process is ended without waiting for the server loop.
FORCE_AFTER_S = 10.0


class IdleClock:
    """The time of the last use; ``touch`` is thread-safe enough (one float store)."""

    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self._clock = clock
        self._last = clock()

    def touch(self) -> None:
        self._last = self._clock()

    def idle_s(self) -> float:
        return self._clock() - self._last


def seconds(idle_stop_min) -> float:
    """The idle limit in seconds; ``0`` when the setting is unset, zero or not a number (never stop)."""
    try:
        value = float(idle_stop_min or 0)
    except (TypeError, ValueError):
        return 0.0
    return value * 60.0 if value > 0 else 0.0


def install(app, idle_stop_min) -> Optional[IdleClock]:
    """Count requests on ``app`` (not the health probe); ``None`` and nothing registered when the limit is 0."""
    if not seconds(idle_stop_min):
        return None
    from flask import request
    clock = IdleClock()

    @app.before_request
    def _touch():
        if request.path.rstrip("/") != HEALTH_PATH:
            clock.touch()

    return clock


def watch(clock: IdleClock, limit_s: float, stop: Callable[[], None], poll_s: Optional[float] = None) -> Optional[threading.Thread]:
    """Call ``stop`` once ``clock`` has been idle for ``limit_s`` seconds; a daemon thread, or ``None`` for a limit of 0."""
    if not limit_s or limit_s <= 0:
        return None
    poll = poll_s if poll_s else max(0.05, min(30.0, limit_s / 4))

    def run():
        while True:
            time.sleep(poll)
            if clock.idle_s() >= limit_s:
                logger.info(f"No request for {limit_s / 60:g} minutes: stopping (server.idle_stop_min)")
                stop()
                return

    thread = threading.Thread(target=run, name="annzarro-idle-stop", daemon=True)
    thread.start()
    return thread


def stop_process() -> None:
    """End this server: interrupt the serving loop (a clean exit), and force it if that has not worked in ``FORCE_AFTER_S``."""
    import _thread
    timer = threading.Timer(FORCE_AFTER_S, os._exit, args=(0,))
    timer.daemon = True
    timer.start()
    _thread.interrupt_main()
