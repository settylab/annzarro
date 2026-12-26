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


def leave(_exc=None) -> None:
    guest = g.pop("share_place", None)
    if guest is None:
        return
    places = _places()
    with places.lock:
        places.taken[guest] -= 1
        if not places.taken[guest]:
            del places.taken[guest]
