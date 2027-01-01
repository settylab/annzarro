"""The hooks that hold the numbers of a data request against the file they are read from (core/axis_marks.py).

A page sends ``mark=`` with each request that names cells or genes by place, or is answered by place. A request without
one, of an older page or a script, is answered as ever. The names' half of the mark is held here, for every data route and
before a 304; the half of the rows where the part is resolved (core/subset.py resolve). After the read the files are
looked at once more: a reply that is whole is replaced, a streamed one ends before its last piece, without which no
reader of these streams takes it; a computed one says so in its own frame (``axis_marks.held_frames``).

409 ``cells_changed``: not 404, which closes the dataset in the page, nor 503, which is asked again by itself. 503
``cells_compared``: nobody knows yet; the page asks until somebody does (static/js/utils/cells-mark.js).
"""

import logging
import os
import time

from flask import g, jsonify, request, session

from ..core import axis_marks
from ..core.remote import is_remote_path

logger = logging.getLogger(__name__)

#: Computed answers: their streams hold their own result
FRAMED = ("application/x-annzarro-score-stream", "application/x-annzarro-groups-stream")


def _refused():
    response = jsonify({"error": axis_marks.MESSAGE, "reason": axis_marks.REASON})
    response.status_code = 409
    response.headers["Cache-Control"] = "no-store"
    return response


def _ask_again():
    response = jsonify({"error": str(axis_marks.Comparing()), "reason": "cells_compared", "retry_after_s": 2})
    response.status_code = 503
    response.headers.update({"Cache-Control": "no-store", "Retry-After": "2"})
    return response


def _held(pieces, asked):
    """The pieces of a streamed reply, the last one only while the file is the one they were read from."""
    try:
        last = None
        for piece in pieces:
            if last is not None:
                yield last
            last = piece
        if not asked.still(ending=True):
            raise axis_marks.CellsChanged()
        if last is not None:
            yield last
    finally:
        close = getattr(pieces, "close", None)
        if close:
            close()


def begin(dataset_path):
    """For ``/data/subset`` without a mark (an opening, a Refresh): the names as they are now, looked at anew. A local
    store whose names cannot be looked at is being written: once more, else the page has no mark, as for a remote one."""
    if "axis_asked" not in g:
        until = time.monotonic() + (axis_marks.OPEN_WAIT_S if axis_marks.enabled() else 0.0)
        while (now := axis_marks.opened(dataset_path)) is None and not is_remote_path(dataset_path) \
                and os.path.exists(dataset_path) and time.monotonic() < until:
            time.sleep(0.1)
        if now is None and axis_marks.enabled() and not is_remote_path(dataset_path):
            logger.warning("The files of the names of %s cannot be looked at: its page is not told of other cells", dataset_path)
        g.axis_asked = axis_marks.Asked(dataset_path, f"{now or ''}.", now)
        axis_marks.asked.set(g.axis_asked)
        g.axis_begun = True
    return g.axis_asked


def install(app, prefix):
    """Register the hooks; after those that decide who may read the dataset."""

    @app.before_request
    def _hold_the_mark():
        axis_marks.asked.set(None)
        mark, dataset_path = request.args.get("mark"), request.args.get("dataset_path")
        if not mark or not dataset_path or not request.path.startswith(prefix):
            return None
        if is_remote_path(dataset_path) and app.config.get("auth_enabled") and not session.get("user_id"):
            return None         # nobody is signed in: the route refuses it, and no other server is asked for it
        g.axis_asked = axis_marks.Asked(dataset_path, mark)
        axis_marks.asked.set(g.axis_asked)
        return None

    @app.after_request
    def _still_the_same(response):
        asked = g.get("axis_asked")
        if asked is None or response.status_code not in (200, 304):
            return response
        if response.mimetype in FRAMED:
            return response
        if response.is_streamed:
            response.response = _held(response.response, asked)
            return response
        try:
            if g.get("axis_begun"):         # nothing is shown yet: the new file is asked, once it is whole
                return response if asked.now is None or asked.unmoved() else _ask_again()
            return response if asked.still() else _refused()
        except axis_marks.Comparing:
            return _ask_again()

    app.register_error_handler(axis_marks.CellsChanged, lambda _exc: _refused())
    app.register_error_handler(axis_marks.Comparing, lambda _exc: _ask_again())
