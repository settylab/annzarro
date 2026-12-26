"""What guests of share links may ask at once, in each worker. Beside it all browsers of a link are one user of the budgets every user shares
(``read_guard``, ``cell_groups``)."""
from __future__ import annotations

import threading
import time

from flask import current_app, g, request

from .admin.guard import RateLimiter

#: chosen: requests a minute of one link; calculations at a time of one link, and of all guests
REQUESTS, OF_ONE, OF_ALL = 600, 1, 2
CALCULATE = frozenset({"cell_groups_route", "gene_score_route"})
WAIT_S = 2
#: chosen: seconds after which an answer that is still being sent asks again whether its link is open
LOOK_S = 1
steps = time.monotonic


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
    """The blocks of an answer that is sent after its request is over. It ends where ``open_still`` says no, and holds the calculation's place until then."""

    def __init__(self, blocks, open_still, free):
        self.blocks, self.inner, self.open_still, self.free, self.looked = blocks, iter(blocks), open_still, free, steps()

    def __iter__(self):
        return self

    def __next__(self):
        try:
            block = next(self.inner)
        except BaseException:           # the last block is out, or the answer failed
            self.close()
            raise
        if steps() - self.looked >= LOOK_S:         # after the wait for the block, which may have been long
            if not self.open_still():
                self.close()
                raise StopIteration
            self.looked = steps()
        return block

    def close(self):
        try:
            for part in (self.inner, self.blocks):
                getattr(part, "close", lambda: None)()
        finally:
            free, self.free = self.free, lambda: None
            free()


def follow(response, guest) -> None:
    """Let ``response`` end with the link of ``guest`` where it is sent block by block."""
    if not response.is_streamed or response.status_code >= 400:          # an error is no calculation any more
        return
    app, places, held = current_app._get_current_object(), _places(), g.pop("share_place", None)

    def open_still():
        from . import share_links
        with app.app_context():
            return share_links.dataset_of(guest, app.config) is not None and share_links.look(app.config, guest) is None
    response.response = _Followed(response.response, open_still, lambda: _free(places, held))


def leave(_exc=None) -> None:
    _free(_places(), g.pop("share_place", None))


def _free(places, guest) -> None:
    if guest is None:
        return
    with places.lock:
        places.taken[guest] -= 1
        if not places.taken[guest]:
            del places.taken[guest]
