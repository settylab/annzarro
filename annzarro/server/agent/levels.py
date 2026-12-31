"""Levels above Ask (M3 contract section 8): ``<state_dir>/run/levels.json`` holds ``{<grant id>: {"level", "page", "until"}}``.

A level is held by one page for one grant, for ``LEASE_S`` seconds from its last renewal. It is never written to ``agents.json``: a grant's
stored level is always Ask. Whether a proposal may be applied without the user is decided here, at the accept (:func:`may_apply`), from what
holds at that moment; the page's own word is not asked (invariants 8 and 12).

A level ends with its lease, when its page says goodbye (:func:`.pages.left`), at Lock and at a start of the server (the file goes), and when its grant is revoked, paused or past its life, or
the cap falls below it. :func:`sweep` removes such a row and records the fall; reading never depends on the sweep having run.

The page sends the same body to choose a level and to keep one. ``renew`` tells them apart: a renewal extends a live lease of that page at
that level and never creates one (ruled 2026-12-12), so a Stop, a Pause, a restart or another page's take-over is not undone by the holder.

A choice is one step against any other decision of the user, in any worker: it is judged and written while the grant store's lock is held, and
this file's lock is taken inside it (the order of :mod:`.store`). What raises needs the version the user saw (:mod:`.grants`).

While a level holds, images need no question either, where the page's question named them: the row then has a mark in ``images``, which stays
over renewals and is new after every end. A drawing keeps the mark it was made under (:func:`.renders.may_draw`), so a later level gives
nothing of an earlier one.
"""
from __future__ import annotations

import os
import secrets

from annzarro.server import atomic_store
from annzarro.server.policy import agents as settings

from . import activity, forms, grants, key_grants, owner, pages, store
from .files import cached

FILE = "levels.json"
LEVELS = settings.LEVELS               # ordered: each includes the ones before it
LEASE_S = 150                          # chosen (contract 8.1)
RENEW_S = 30                           # chosen: how often the page keeps a lease; a lease outlives several missed renewals
#: The page's own rule, which nothing here enforces: after this many Undos of the user within ``UNDO_WINDOW_S`` the page stops applying
#: what an agent proposes without asking (``static/js/agents/proposal-auto.js``).
UNDOS_MAX = 3
UNDO_WINDOW_S = 3600
#: More tiles than this arrive closed and are never applied unasked: the link's own rule (``app/open-view.js MAX_PANELS`` in the page).
MAX_UNASKED_PANELS = 24

TEXT = {"add": 'You let "{name}" add panels without asking.', "change": 'You let "{name}" change this view without asking.'}
TEXT_IMAGES = {"add": 'You let "{name}" draw images and add panels without asking.', "change": 'You let "{name}" draw images and change this view without asking.'}
ASKS_AGAIN = 'You set "{name}" to ask again.'
FELL = '"{name}" asks again.'


def path(config) -> str:
    return str(owner.run_dir(config) / FILE)


def max_level(config) -> str:
    return settings.setting(config, "agent.max_level")


def _rank(level) -> int:
    return LEVELS.index(level) if level in LEVELS else 0


def _rows(config) -> dict:
    """The file as it is now; treat it as read-only."""
    return cached(path(config), {}, forms.LEVELS).get()


def _ended(config, data, gid, row, now):
    """Why the row is no level any more, or None while it holds."""
    grant = data["grants"].get(gid)
    if grant is None or grant["status"] != "allowed" or not grants.live(grant, now):
        return "ended"
    if grant["paused"] or data["paused"].get(grant["user"]):
        return "paused"
    if now >= row["until"]:
        return "lapsed"
    if _rank(row["level"]) > _rank(max_level(config)):
        return "above_cap"
    if _of_another_page(config, grant, row["page"]):
        return "other_page"
    if pages.left(config, grant["user"], row["page"]):
        return "closed"
    return None


def _of_another_page(config, grant, load) -> bool:
    """An agent with a key belongs to one page (:mod:`.key_grants`); no other holds a level for it, also not one that did before it moved. A level is
    held by one ``load`` of a page, so that it ends with a reload; which loads are the agent's page's, :mod:`.pages` knows."""
    return bool(grant.get("key") and grant.get("page") and load not in pages.loads(config, grant["user"], grant["page"]))


def held(config, data, gid, now):
    """The row of the level that ``gid`` has now, or None. ``data``: the grant store."""
    row = _rows(config).get(gid)
    return row if row is not None and _ended(config, data, gid, row, now) is None else None


def images_mark(config, data, gid, now):
    """The mark of the level under which ``gid`` draws without a question now, or None."""
    row = held(config, data, gid, now)
    return row.get("images") if row and _rank(row["level"]) > 0 else None


def holds(config, gid, load) -> bool:
    """Whether ``load`` is the one load of a page that the level of ``gid`` was given in."""
    row = _rows(config).get(gid)
    return load is not None and row is not None and row["page"] == load


def of(config, grant) -> dict:
    """``{"level", "level_page", "max_level"}``: the level in force now; without a configuration (no server to hold one) Ask."""
    if config is None:
        return {"level": "ask", "level_page": None, "max_level": "ask"}
    row = held(config, store.read(config), grant["id"], grants.clock())
    return {"level": row["level"] if row else "ask", "level_page": row["page"] if row else None, "max_level": max_level(config)}


def may_apply(config, grant, proposal, page):
    """``(True, None)`` when ``proposal`` (a store row) may be applied by ``page`` without the user, else ``(False, <fixed word>)``."""
    now, data, gid = grants.clock(), store.read(config), grant["id"]
    row = _rows(config).get(gid)
    why = None if row is None else _ended(config, data, gid, row, now)
    current = data["grants"].get(gid)
    if current is None or current["status"] != "allowed" or not grants.live(current, now):
        return False, "not_allowed"
    if current["paused"] or data["paused"].get(current["user"]):
        return False, "paused"
    if row is None or why == "lapsed":
        return False, "level_ask"
    if why is not None:
        return False, why
    if row["page"] != page:
        return False, "other_page"
    why = _beyond(row["level"], proposal)
    return why is None, why


def _beyond(level, proposal):
    """Why ``level`` does not let ``proposal`` through, whichever page shows it, or None."""
    replace = proposal["mode"] != "add"
    if replace and level != "change":
        return "mode"
    if replace and proposal["has_subset"]:
        return "subset"                       # the cells shown are the user's: any "subset" key asks
    count = proposal["tiles"] if replace else len(proposal["panels"])
    if not proposal.get("counted") or not count:
        return "level_ask"                    # a count that is not the set's own, or zero, never means few enough
    return "too_many_panels" if count > MAX_UNASKED_PANELS else None


def always_asks(proposal):
    """Why ``proposal`` waits for the user whatever the agent may do without asking, or None: the page says so on the card and offers no wider level."""
    return _beyond("change", proposal)


def outlook(config, grant, proposal):
    """What :func:`may_apply` would say of ``proposal`` now to the page that holds the level: a fixed word, or None where it may pass."""
    row = held(config, store.read(config), grant["id"], grants.clock())
    return "level_ask" if row is None else _beyond(row["level"], proposal)


# ---- changes ----------------------------------------------------------------------------------------------------------------

def _update(config, mutate):
    """``mutate(rows)`` under the file's lock; written only when it changed something."""
    where = path(config)
    with atomic_store.locked(where):
        rows = atomic_store.read_json(where, {}, forms.LEVELS)
        before = {k: dict(v) for k, v in rows.items()}
        result = mutate(rows)
        if rows != before:
            atomic_store.write_json(where, rows)
        return result


def _record(config, grant, level, template, why=None, address=None, images=False):
    detail = {"level": level, **({"why": why} if why is not None else {}), **({"images": True} if images else {})}
    activity.record(config, user=grant["user"], text=activity.phrase(template, name=grant["name"]), action="agent.level",
                    grant=grant["id"], agent=grant["name"], via="web", address=address, detail=detail)


def _remove(config, chosen) -> None:
    """Remove the rows ``chosen(data, gid, row, now)`` gives a reason for, and record each fall."""
    if not os.path.exists(path(config)):
        return
    data, now = store.read(config), grants.clock()
    if not any(chosen(data, gid, row, now) for gid, row in _rows(config).items()):
        return
    with store.held(config) as data:       # a level chosen since that look is judged by what let it be chosen
        gone = _take(config, data, chosen, now)
    _fell(config, data, gone)


def _take(config, data, chosen, now) -> list:
    """Under the store's lock: the rows ``chosen`` gives a reason for go. Returns ``[(grant id, reason)]``."""
    def mutate(rows):
        gone = [(gid, why) for gid, why in ((gid, chosen(data, gid, row, now)) for gid, row in rows.items()) if why]
        for gid, _ in gone:
            del rows[gid]
        return gone
    return _update(config, mutate)


def _fell(config, data, gone):
    for gid, why in gone:
        grant = data["grants"].get(gid)
        if grant is not None:
            _record(config, grant, "ask", FELL, why)


def sweep(config) -> None:
    """Every level that ended by itself goes, with its records."""
    _remove(config, lambda data, gid, row, now: _ended(config, data, gid, row, now))


def loaded_anew(config, user, page, load) -> None:
    """The page ``page`` was loaded anew, as ``load``: what was given in a load of it before ends."""
    before = [one for one in pages.loads(config, user, page) if one != load]
    _remove(config, lambda data, gid, row, now: "closed" if row["page"] in before and data["grants"].get(gid, {}).get("user") == user else None)


def lock(config, user) -> None:
    """Lock: every level of ``user`` goes, what waits for an agent is taken back and the user's version moves, in one step, so that no raise
    sent before it holds after it."""
    gone = {}      # of every run: a step may run more than once (outside.py), and a later one finds the level gone from its own store

    def run(data):
        grants.user_decided(data, user)
        key_grants.lock(data, user, grants.clock())
        gone.update(_take(config, data, lambda data, gid, row, now: "locked" if data["grants"].get(gid, {}).get("user") == user else None,
                          grants.clock()))
        return data
    _fell(config, store.update(config, run), list(gone.items()))
    pages.close(config, user)


def new_key(config) -> list:
    """What a new key of AnnZarro ends, besides the key: every grant, request and invitation of every user, and the owner's pages lock as
    by Lock. No page is open until it is heard of again. Returns the rows that ended. Done twice it is the same end."""
    owner.lock(config)
    ended = store.update(config, lambda data: [dict(row) for row in key_grants.new_key(data, grants.clock())])
    drop_all(config)
    pages.clear(config)
    return ended


def drop_all(config) -> None:
    """At a start and at a clean stop of the server."""
    try:
        os.unlink(path(config))
    except OSError:
        pass


def stamp(config, user):
    """For ``GET state``'s tag, the user's own levels: one that lapsed is swept first, so that its end is a change."""
    sweep(config)
    held = store.read(config)["grants"]
    return {gid: row for gid, row in _rows(config).items() if held.get(gid, {}).get("user") == user}


def renew(config, user, gid, level, page) -> dict:
    """The page keeps the level it holds: a live lease of that page at that level is extended. Nothing is created and no version moves.
    Returns the grant."""
    sweep(config)
    data, now = store.read(config), grants.clock()
    grant = grants.owned(data, user, gid)

    def mutate(rows):
        row = rows.get(gid)
        if row is not None and (row["page"], row["level"]) == (page, level) and _ended(config, data, gid, row, now) is None:
            row["until"] = now + LEASE_S
    _update(config, mutate)
    return grant


def give_back(config, user, gid, page) -> dict:
    """The page closes: the level it holds itself ends, and no other. Returns the grant."""
    grant = grants.owned(store.read(config), user, gid)
    _remove(config, lambda data, one, row, now: "closed" if one == gid and row["page"] == page else None)
    return grant


def choose(config, user, gid, level, page, seen=None, address=None, images=False) -> dict:
    """The user's choice of a level for ``page``; returns the grant as it was decided. ``GrantError`` for another's grant (404), a raise on an older state, a grant that is not
    allowed or paused (409) and a level above the cap (403). A level that another page holds is a raise also where it is lower: it gives
    this page something. On an older state the other page's level is then lowered to it, and this page gets none. So it is from a page that is
    not the agent's own, whatever the state: that page would not keep the level. ``images``: the question the user answered named the images."""
    sweep(config)

    def put(data, rows):
        grant, now, old = grants.owned(data, user, gid), grants.clock(), rows.get(gid)
        if old is not None and _ended(config, data, gid, old, now) is not None:
            del rows[gid]
            old = None
        if level == "ask":
            return grant, "ask" if rows.pop(gid, None) else None, None
        have, elsewhere = _rank(old["level"]) if old else 0, old is not None and old["page"] != page
        mark = old.get("images") if old else None
        moved = (_rank(level) > have or elsewhere or (images and not mark)) and seen != grants.version(data, grant)
        refusal = grants.MOVED if moved else "other_page" if _of_another_page(config, grant, page) or pages.left(config, user, page) else None
        if refusal and _rank(level) >= have:
            return grant, None, refusal
        if grant["status"] != "allowed" or not grants.live(grant, now):
            raise grants.GrantError("not_allowed", 409)
        if grant["paused"] or data["paused"].get(user):
            raise grants.GrantError("paused", 409)
        if _rank(level) > _rank(max_level(config)):
            raise grants.GrantError("above_cap", 403)
        if refusal:
            rows[gid] = {**old, "level": level, "images": mark if images else None}
        else:
            rows[gid] = {"level": level, "page": page, "until": now + LEASE_S, "images": (mark or secrets.token_hex(8)) if images else None}
        return grant, None if old and (old["page"], old["level"], bool(mark)) == (page, level, bool(images)) else level, refusal

    done, refusal = [], None

    def run(data):
        grant, changed, code = _update(config, lambda rows: put(data, rows))
        grants.decided(grant)
        done.append((dict(grant), changed))
        if code:
            raise grants.GrantError(code, 409, keeps=True)      # the version moves with every choice, a refused one too
    try:
        store.update(config, run)
    except grants.GrantError as error:
        if not error.keeps:
            raise
        refusal = error
    # a step may run more than once (outside.py): the grant as the last run has it, and what changed from the run that changed it, for the
    # level is written within the step and a later run finds it so
    grant, changed = done[-1][0], next((word for _, word in done if word), None)
    if changed:
        _record(config, grant, changed, ASKS_AGAIN if changed == "ask" else (TEXT_IMAGES if images else TEXT)[changed], address=address,
                images=images and changed != "ask")
    if refusal is not None:
        raise refusal
    return grant
