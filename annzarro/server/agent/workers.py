"""The entrance for agents under gunicorn (``annzarro serve``), whose own listeners all speak the page's protocol (contract 0.10.0, 4.5).

The master opens the entrance's sockets once, before it forks. Each worker serves them beside the page, with the key read from its file. A
worker that stops takes no new connection at the entrance, which the other workers then answer, and finishes the requests it has within
gunicorn's grace time. The functions are called by the hooks of ``gunicorn_config``, only where agents and the entrance are on.
"""
from __future__ import annotations

import threading
import time

from annzarro.server import listeners

WATCH_S = 0.25          # chosen: how often a worker's own "stop" is looked at; gunicorn has no hook for that moment
MARGIN_S = 1            # chosen: a worker is done this long before gunicorn would end it


def open_in_master(config, log) -> None:
    """Make the key and take the port, or find out why agents stay off; the workers inherit either. ``config`` names the listeners held."""
    from . import entrance, ready
    instance, problem = ready(config, not config.get("auth_enabled", True))
    sockets = []
    if not problem:
        sockets, problem, line = entrance.open_for_workers(config, instance)
        if line:
            log.info("%s", line)
    listeners.handed_over = (sockets, problem)


def serve(worker) -> None:
    """In a worker that has its app."""
    opened = _entrance_of(worker)
    if opened:
        opened.start(worker.wsgi)
        threading.Thread(target=_watch, args=(worker, opened), daemon=True, name="agent-entrance-watch").start()


def finish(worker) -> None:
    """In a worker that is about to end, after its page connections."""
    opened = _entrance_of(worker)
    if opened:
        began = getattr(worker, "annzarro_stops", None) or time.monotonic()
        opened.close()
        if not getattr(worker, "annzarro_at_once", False):
            opened.finish(began + worker.cfg.graceful_timeout - MARGIN_S)


def _watch(worker, opened) -> None:
    while worker.alive:
        time.sleep(WATCH_S)
    worker.annzarro_stops = time.monotonic()
    opened.close()


def _entrance_of(worker):
    return getattr(getattr(worker, "wsgi", None), "extensions", {}).get("annzarro_agent_entrance")
