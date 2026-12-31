"""What guests of share links may ask at once, in each worker. Beside it all browsers of a link are one user of the budgets every user shares
(``read_guard``, ``cell_groups``)."""
from __future__ import annotations

import threading

from flask import current_app, g, request

from .admin.guard import RateLimiter

#: chosen: requests a minute of one link; calculations at a time of one link, and of all guests
REQUESTS, OF_ONE, OF_ALL = 600, 1, 2
CALCULATE = frozenset({"cell_groups_route", "gene_score_route"})
WAIT_S = 2


class _Places:
    def __init__(self):
        self.lock, self.taken, self.rate = threading.Lock(), {}, RateLimiter()


def _places() -> _Places:
    return current_app.extensions.setdefault("annzarro_share_places", _Places())


def enter(guest):
    """None: the request of ``guest`` may go on; else ``(why, seconds to wait)``. A calculation holds its place until the request is over."""
    places = _places()
    wait = places.rate.take(guest, REQUESTS)
    if wait is not None:
        return "too_many_requests", wait
    if request.endpoint in CALCULATE:
        with places.lock:
            if places.taken.get(guest, 0) >= OF_ONE or sum(places.taken.values()) >= OF_ALL:
                return "busy_calculating", WAIT_S
            places.taken[guest] = places.taken.get(guest, 0) + 1
        g.share_place = guest
    return None


class _Followed:
    """The blocks of an answer that is sent after its request is over. Each is asked for with ``open_still`` once it is
    made, since what it holds may have been read just before; it ends where that says no, and holds the calculation's place until then."""

    def __init__(self, blocks, open_still, over):
        self.blocks, self.inner, self.open_still, self.over, self.sent = blocks, iter(blocks), open_still, over, 0

    def __iter__(self):
        return self

    def __next__(self):
        try:
            block = next(self.inner)
        except BaseException:           # the last block is out, or the answer failed
            self.close()
            raise
        if not self.open_still():
            self.close()
            raise StopIteration
        self.sent += len(block)
        return block

    def close(self):
        try:
            for part in (self.inner, self.blocks):
                getattr(part, "close", lambda: None)()
        finally:
            over, self.over = self.over, lambda sent: None
            over(self.sent)


def follow(response, guest) -> None:
    """Let ``response`` end with the link of ``guest`` where it is sent block by block."""
    if not response.is_streamed or response.status_code >= 400:          # an error is no calculation any more
        return
    from . import share_usage
    app, places, held = current_app._get_current_object(), _places(), g.pop("share_place", None)

    def open_still():
        from . import share_links
        with app.app_context():
            return share_links.dataset_of(guest, app.config) is not None and share_links.look(app.config, guest) is None

    def over(sent):
        _free(places, held)
        share_usage.count(app, guest, 0, sent)
    response.response = _Followed(response.response, open_still, over)


def leave(_exc=None) -> None:
    _free(_places(), g.pop("share_place", None))


def _free(places, guest) -> None:
    if guest is None:
        return
    with places.lock:
        places.taken[guest] -= 1
        if not places.taken[guest]:
            del places.taken[guest]
