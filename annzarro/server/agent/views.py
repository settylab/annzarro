"""The user's current view, for ``get_view`` (amendment 1, "What the agent may know about the open view"; M2-CONTRACT 3h item 2).

Kept in the run directory, ``view-<first 16 hex of SHA-256(user key)>.json`` (0600, through ``atomic_store``), because the server runs
several worker processes and a view in one worker's memory would be answered from whichever worker the agent happens to reach: nothing,
or an older view than the user's. One view **per page** (a tab), the newest ``MAX_PAGES`` of them, each 30 minutes, so that a tab on a
dataset no agent holds says nothing about another tab's view. What is kept is the normal form (:mod:`.view_form`), never the upload, at
most 1 MiB a view; all go when the tick is cleared, at revoke, at Pause all, at Lock, and with the run directory at start and stop.
Never logged. What the page uploads is the applied subset and ``dormant``, a count: the content of the user's filter intent never
reaches the server (design-0100-filter-intent R1).
"""
from __future__ import annotations

import glob
import hashlib
import json
import os
import time

from annzarro.server import atomic_store

from . import owner, pages, tokens
from .view_form import VIEW_KEYS, normal      # noqa: F401  (the normal form is part of this module's surface)

MAX_BYTES = 1 << 20
TTL_S = 1800
RESEND_S = 600       # chosen: the page sends an unchanged view again after this long, well within ``TTL_S``
MAX_PAGES = 4        # chosen
PREFIX = "view-"


def _path(config, user) -> str:
    return str(owner.run_dir(config) / f"{PREFIX}{hashlib.sha256(user.encode('utf-8')).hexdigest()[:16]}.json")


def _live(found, user, mine) -> dict:
    """The kept views of a store's content, by page: this user's (``mine(account)``), complete and younger than their 30 minutes."""
    if not isinstance(found, dict) or found.get("user") != user or not isinstance(found.get("pages"), dict):
        return {}
    now = time.time()
    return {page: v for page, v in found["pages"].items()
            if isinstance(v, dict) and {"dataset", "view", "panels", "dormant", "at"} <= set(v) and now - v["at"] <= TTL_S
            and mine(v.get("account"))}


def _read(config, user) -> dict:
    try:
        return _live(atomic_store.read_json(_path(config, user), None), user,
                     lambda account: tokens.same_account(config, user, account))
    except (OSError, ValueError):
        return {}                       # a damaged file is no view


def _shown_now(config, user, load, entry) -> bool:
    """Whether the page still shows the dataset it sent this view of: not once it was closed, or said since that another one or none is open. It
    counts again when the page comes back. Of a load nothing was heard of, the view is taken as sent."""
    said = pages.said_of(config, user, load)
    return said is None or not said["bye"] and bool(said.get("open")) and said.get("turn") == entry.get("turn")


def _change(config, user, mutate) -> None:
    """``mutate(pages)`` under the file's lock; a file that would hold no view is removed."""
    path = _path(config, user)
    with atomic_store.locked(path):
        pages = _read(config, user)
        mutate(pages)
        if pages:
            newest = sorted(pages, key=lambda page: pages[page]["at"], reverse=True)[:MAX_PAGES]
            atomic_store.write_json(path, {"user": user, "pages": {page: pages[page] for page in newest}}, mode=0o600)
        else:
            try:
                os.unlink(path)
            except OSError:
                pass


def put(config, user, page, dataset, view, panels, dormant=0, filtered=True, drawn=None, filters=None, late=False) -> bool:
    """Keep the page's view (already in normal form); False when it is too large. ``filtered``: it chooses cells or genes by a condition
    (``told.has_condition``, of the upload: the normal form does not hold a table's conditions). ``drawn``: ``{panel id: drawing id}`` of the plots the user added from a drawing.
    ``filters``: the digests of its tables' filters (:mod:`.table_filters`). What an agent has seen of this page stays.
    ``late``: the page has said since that it has another dataset open, or none, so no agent is given this view (:func:`_shown_now`)."""
    try:
        size = len(json.dumps({"view": view, "panels": panels}, separators=(",", ":")))
    except (TypeError, ValueError):
        return False
    if size > MAX_BYTES:
        return False
    entry = {"dataset": dataset, "view": view, "panels": panels, "dormant": dormant, "filtered": bool(filtered), "drawn": drawn or {}, "at": time.time(),
             "account": tokens.account_of(config, user), "filters": filters or {}, "turn": None if late else (pages.said_of(config, user, page) or {}).get("turn")}

    def keep(pages):
        old = pages.get(page)
        pages[page] = {**entry, "seen": old.get("seen", {}) if old and old["dataset"] == dataset else {}}
    _change(config, user, keep)
    return True


def get(config, user, name_of, of=None):
    """The newest kept view of what a page shows now, whose dataset ``name_of(dataset)`` knows (the grant's own name for it, else None), as ``get_view`` answers
    it: ``{"dataset", "age_s", "view", "panels", "dormant", "filtered", "drawn", "filters"}`` (the last as ``(page, digests)``); None when there is none. ``of``: only the views these page loads sent."""
    kept = _read(config, user)
    for load, entry in sorted(((k, v) for k, v in kept.items() if (of is None or k in of) and _shown_now(config, user, k, v)), key=lambda kv: kv[1]["at"], reverse=True):
        name = name_of(entry["dataset"])
        if name is not None:
            return {"dataset": name, "age_s": max(0, int(time.time() - entry["at"])), "view": entry["view"],
                    "panels": entry["panels"], "dormant": entry["dormant"], "filtered": entry.get("filtered", True), "drawn": entry.get("drawn") or {},
                    "filters": (load, entry.get("filters") or {})}
    return None


def handed(config, user, page, gid, filters) -> None:
    """The agent of ``gid`` was handed the view of ``page`` with these tables' filters, or set them there: they add to what it has seen."""
    if not filters or not os.path.exists(_path(config, user)):
        return

    def see(pages):
        if page in pages:
            seen = pages[page].setdefault("seen", {})
            seen[gid] = {**seen.get(gid, {}), **filters}
    _change(config, user, see)


def seen(config, user, page, gid, stored) -> dict:
    """The digests of the filters the agent of ``gid`` has seen on ``page`` with the dataset ``stored(entry's dataset)`` says is meant."""
    entry = _read(config, user).get(page)
    return (entry.get("seen") or {}).get(gid, {}) if entry and stored(entry["dataset"]) else {}


def held(config, user) -> bool:
    """Whether the server holds a view of what a page of ``user`` shows now (from any page, younger than its 30 minutes)."""
    return any(_shown_now(config, user, load, entry) for load, entry in _read(config, user).items())


def drop_page(config, user, page) -> None:
    """Forget one page's view (that page moved to a dataset no agent holds)."""
    if os.path.exists(_path(config, user)):
        _change(config, user, lambda pages: pages.pop(page, None))


def drop(config, user) -> None:
    try:
        os.unlink(_path(config, user))
    except OSError:
        pass


def drop_all(config) -> None:
    """Every kept view (the run directory's emptying at start and stop, and Pause all for one user is :func:`drop`)."""
    for path in glob.glob(str(owner.run_dir(config) / f"{PREFIX}*.json")):
        try:
            os.unlink(path)
        except OSError:
            pass
