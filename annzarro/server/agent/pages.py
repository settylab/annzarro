"""Which pages of which user are open: ``<state_dir>/run/pages.json`` (contract 0.10.0, 3.3).

A page is a browser tab, from its first load until it is closed; its id (16 hex) is the browser's and is no secret, so a page is kept under
its user and means nothing under another. A **load** is one load of it: a tab that is reloaded, or two tabs that share an id, are one page
with several loads, and each speaks for itself.

``open``: a word of the page was heard in the last ``OPEN_S`` seconds. ``gone``: the page said goodbye. A goodbye counts ``GONE_S`` seconds
after it was said, if nothing was heard of the page since, so a reload is none. A load that never said one, asleep or crashed, delays that
until it was silent for ``ASLEEP_S``. **Silence alone never makes a page gone**: a hidden or sleeping tab says nothing. The moment a page went
is written down when the next word of it comes, so a page that comes back later does not undo it.

A start forgets the pages but for the goodbyes (:func:`restarted`). The file decides no right: a page is proven by its request."""
from __future__ import annotations

import logging
import os

from annzarro.server import atomic_store

from . import forms, grants, owner
from .files import cached

logger = logging.getLogger(__name__)

FILE = "pages.json"
OPEN_S = 90             # chosen, as the next
GONE_S = 30
ASLEEP_S = 600          # the life of a request
ASK_S = 30              # an open page asks at least this often; a word of the same load is written no more often either
KEEP_S = 3600           # chosen: a silent page is forgotten (its agents have no open page either way)
MAX_PAGES = 32          # chosen: pages of one user, and loads of one page
MAX_LOADS = 8


def _path(config) -> str:
    return str(owner.run_dir(config) / FILE)


def _all(config) -> dict:
    try:
        return cached(_path(config), {}, forms.PAGES).get()
    except (OSError, ValueError):
        return {}


def _entry(config, user, page) -> dict:
    return _all(config).get(user, {}).get(page) or {}


def _last(entry) -> float:
    return max([entry.get("pressed") or 0, *(load["seen"] for load in entry.get("loads", {}).values())], default=0)


def _gone(entry, now):
    """When the page went, the last time it did, or None."""
    loads, before = entry.get("loads", {}).values(), entry.get("gone")
    said = max((load["bye"] for load in loads if load["bye"]), default=None)
    open_still = [load["seen"] for load in loads if not load["bye"]]
    if said is None or max([entry.get("pressed") or 0, *open_still]) > said:
        return before
    due = max([said + GONE_S, *(seen + ASLEEP_S for seen in open_still)])
    return due if now >= due else before


def gone_at(config, user, page):
    return _gone(_entry(config, user, page), grants.clock())


def is_open(config, user, page) -> bool:
    entry, now = _entry(config, user, page), grants.clock()
    last = _last(entry)
    return not entry.get("before") and now - last < OPEN_S and last > (_gone(entry, now) or 0)


def of_user(config, user) -> list:
    return list(_all(config).get(user, {}))


def last_heard(config, user, page) -> float:
    return _last(_entry(config, user, page))


def any_open(config, user) -> bool:
    return any(is_open(config, user, page) for page in of_user(config, user))


def first_since(config, user, when):
    """The first page of the user that opened after ``when``, or None."""
    later = [(entry["opened"], page) for page, entry in _all(config).get(user, {}).items() if entry["opened"] > when]
    return min(later)[1] if later else None


def loads(config, user, page) -> tuple:
    """The loads of a page: the ids under which its views are kept."""
    return tuple(_entry(config, user, page).get("loads", {}))


def said_of(config, user, load):
    """What the load ``load`` last said, under whichever id its page had then, or None: nothing was heard of it."""
    return max((entry["loads"][load] for entry in _all(config).get(user, {}).values() if load in entry["loads"]), key=lambda held: held["seen"], default=None)


def open_datasets(config, user, page=None) -> list:
    """The datasets that the open pages of the user have open, as the pages name them; with ``page`` that one's."""
    now = grants.clock()
    return [held["open"] for one in ([page] if page else of_user(config, user)) if is_open(config, user, one)
            for held in _entry(config, user, one)["loads"].values() if not held["bye"] and held.get("open") and now - held["seen"] < OPEN_S]


def left(config, user, load) -> bool:
    """Whether this load of a page of the user said goodbye and was not heard of since."""
    return any(entry["loads"][load]["bye"] for entry in _all(config).get(user, {}).values() if load in entry.get("loads", {}))


def _change(config, user, page, mutate, make=True):
    """``mutate(entry, now)`` on the page's entry, under the file's lock; None where there is no such page and none is to be made."""
    path = _path(config)
    with atomic_store.locked(path):
        try:
            data = atomic_store.read_json(path, {}, forms.PAGES)
        except ValueError:
            data = {}
        now, mine = grants.clock(), data.setdefault(user, {})
        entry = mine.get(page)
        if entry is None and not make:
            return None
        gone = _gone(entry, now) if entry else None
        if entry is None:
            entry = mine[page] = {"opened": now, "pressed": None, "gone": None, "loads": {}}
        elif make:
            if entry.pop("before", False) or gone != entry["gone"]:
                entry.update(opened=now, gone=gone)         # it comes back
        answer = mutate(entry, now)
        entry["loads"] = dict(sorted(entry["loads"].items(), key=lambda item: item[1]["seen"])[-MAX_LOADS:])
        for name, held in list(data.items()):
            # the one that speaks stays whatever the clock did
            kept = {p: e for p, e in held.items() if e is entry or now - _last(e) < KEEP_S}
            data[name] = dict(sorted(kept.items(), key=lambda item: (item[1] is entry, _last(item[1])))[-MAX_PAGES:])
            if not data[name]:
                del data[name]
        atomic_store.write_json(path, data, mode=0o600, durable=False)
        return answer


def heard(config, user, page, load, opened=None) -> None:
    """The page asked for its state, with the dataset ``opened`` open. ``turn`` counts how often that changed: a view sent before the last change is
    none of what the page shows now. A file that cannot be written does not keep the page from its answer."""
    entry, now = _entry(config, user, page), grants.clock()
    known = entry.get("loads", {}).get(load)
    if known and known.get("open") == opened and not known["bye"] and not entry.get("before") and 0 <= now - known["seen"] < ASK_S:
        return

    def note(entry, now):
        before = entry["loads"].get(load, {})
        entry["loads"][load] = {"seen": now, "bye": None, "byes": before.get("byes", 0), "open": opened,
                                "turn": before.get("turn", 0) + (before.get("open") != opened)}
    try:
        _change(config, user, page, note)
    except (OSError, atomic_store.LockTimeout) as error:
        logger.warning("Agents: the list of open pages cannot be written: %s", type(error).__name__)


def pressed(config, user, page) -> None:
    """The user decided something in this page, so it is open. The decision is stored already: a file that cannot be written is no refusal."""
    try:
        _change(config, user, page, lambda entry, now: entry.update(pressed=now))
    except (OSError, atomic_store.LockTimeout) as error:
        logger.warning("Agents: the list of open pages cannot be written: %s", type(error).__name__)


def goodbye(config, user, page, load, count=1) -> bool:
    """One load of the page is closed, for the ``count``-th time: it may come back (the browser's Back) and go again, and the same goodbye
    may arrive twice. False for a page this user has not. A load nothing was heard of, and a goodbye that was heard, change nothing."""
    def note(entry, now):
        held = entry["loads"].get(load)
        if held and count > held["byes"]:
            held["bye"], held["byes"] = now, count
        return True
    return bool(_change(config, user, page, note, make=False))


def close(config, user) -> None:
    """Lock: no page of the user is open until it is heard of again."""
    if _all(config).get(user):
        atomic_store.update_json(_path(config), lambda data: data.pop(user, None), default={}, form=forms.PAGES)


def restarted(config) -> None:
    """A start: no page is open until it is heard of. What a page said of its going just before the start before ended still holds."""
    if not os.path.exists(_path(config)):
        return

    def keep(data):
        now = grants.clock()
        for user, held in list(data.items()):
            data[user] = {page: {**entry, "gone": _gone(entry, now), "before": True} for page, entry in held.items()
                          if any(load["bye"] for load in entry["loads"].values())}
            if not data[user]:
                del data[user]
    try:
        atomic_store.update_json(_path(config), keep, default={}, form=forms.PAGES)
    except ValueError:
        os.unlink(_path(config))


def clear(config) -> None:
    """No page of any user is open until it is heard of again."""
    try:
        os.unlink(_path(config))
    except OSError:
        pass
