"""How often a share link is used and how much is sent through it, for its owner's list: for each day the times the page was opened and the bytes of the
answers. Never what was asked for: no name of a dataset's part and no address stands here. No right hangs on it.

``<state_dir>/share-usage.json``. Each worker adds up in memory and writes once in :data:`EVERY_S`. What it took to write is gone from memory first, so a
write that fails loses a minute and never counts one twice."""
from __future__ import annotations

import atexit
import copy
import logging
import os
import threading
import time

from flask import after_this_request, current_app, request

from . import atomic_store, share_links
from .agent import forms

FILE = "share-usage.json"
EMPTY = {"version": 1, "links": {}}
#: chosen: seconds a worker adds up before it writes
EVERY_S = 60
MB = 1024 * 1024
FORM = forms.whole(links=forms.Rows(forms.Rows([forms.NUMBER])))
logger = logging.getLogger(__name__)


class _Sums:
    def __init__(self):
        self.lock, self.links, self.timer = threading.Lock(), {}, None


def _sums(app) -> _Sums:
    sums = app.extensions.get("annzarro_share_usage")
    if sums is None:
        sums = app.extensions.setdefault("annzarro_share_usage", _Sums())
        atexit.register(write, app)
    return sums


def _path(config) -> str:
    from .agent.instance import state_dir
    return str(state_dir(config) / FILE)


def today() -> str:
    return time.strftime("%Y-%m-%d", time.localtime(share_links.clock()))


def _add_to(links, lid, day, pages, sent) -> None:
    row = links.setdefault(lid, {}).setdefault(day, [0, 0])
    row[0] += pages
    row[1] += sent


def count(app, guest, pages, sent) -> None:
    """Add what was sent to ``guest``; the next write is at most :data:`EVERY_S` away."""
    if not pages and not sent:
        return
    sums = _sums(app)
    with sums.lock:
        _add_to(sums.links, guest[len(share_links.PREFIX):], today(), pages, sent)
        if sums.timer is None:
            sums.timer = threading.Timer(EVERY_S, write, (app,))
            sums.timer.daemon = True
            sums.timer.start()


def waiting(app):
    """The timer of the next write, or None."""
    return _sums(app).timer


def page_opened() -> None:
    """Count this request, if a guest makes it, as one that opens the page."""
    from . import access
    app, guest = current_app._get_current_object(), access.guest()
    if guest is not None and request.method == "GET":
        after_this_request(lambda response: (response.call_on_close(lambda: count(app, guest, 1, 0)), response)[1])


def follow(response, guest) -> None:
    """Count ``response``, data for ``guest``, once it was sent: its length then, compressed as it went out. One that is sent in blocks is counted by those that went out
    (``share_limits``)."""
    app = current_app._get_current_object()
    if request.method != "HEAD" and response.status_code == 200 and not response.is_streamed:
        response.call_on_close(lambda: count(app, guest, 0, response.calculate_content_length() or 0))


def write(app) -> None:
    """Add this worker's sums to the file. One that cannot be read is left as it is."""
    sums = _sums(app)
    with sums.lock:
        links, sums.links, timer, sums.timer = sums.links, {}, sums.timer, None
    if timer is not None and timer is not threading.current_thread():
        timer.cancel()
    if not links or not os.path.isdir(os.path.dirname(_path(app.config))):
        return

    def add(data):
        for lid, days in links.items():
            for day, (pages, sent) in days.items():
                _add_to(data["links"], lid, day, pages, sent)
        known = share_links.read(app.config)
        for lid in [lid for lid in data["links"] if known and lid not in known]:         # gone from the list meanwhile; none known: the file may be unreadable
            del data["links"][lid]
    _update(app.config, add)


def _update(config, mutate) -> None:
    try:
        atomic_store.update_json(_path(config), mutate, copy.deepcopy(EMPTY), form=FORM)
    except (OSError, ValueError) as exc:
        logger.warning("The usage of share links was not written: %s", exc)


def forget(config, gone) -> None:
    """The links ``gone`` went from the list."""
    if gone and os.path.exists(_path(config)):
        _update(config, lambda data: [data["links"].pop(lid, None) for lid in gone])


def of(config):
    """``of(id)``: ``{"pages", "bytes", "days": [[day, pages, bytes], ...]}`` of a link, the newest day first, up to a minute behind; None: not known.
    In whole megabytes: the length of an answer could tell which column it was."""
    from .agent.files import cached
    try:
        links = cached(_path(config), EMPTY, FORM).get().get("links", {})
    except (OSError, ValueError):
        return lambda lid: None

    def one(lid):
        days = [[day, row[0], row[1] // MB * MB] for day, row in sorted(links.get(lid, {}).items(), reverse=True)]
        return {"pages": sum(d[1] for d in days), "bytes": sum(d[2] for d in days), "days": days}
    return one
