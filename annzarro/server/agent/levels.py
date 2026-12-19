"""Levels above Ask (M3 contract section 8): ``<state_dir>/run/levels.json`` holds ``{<grant id>: {"level", "page", "until"}}``.

A level is held by one page for one grant, for ``LEASE_S`` seconds from its last renewal. It is never written to ``agents.json``: a grant's
stored level is always Ask. Whether a proposal may be applied without the user is decided here, at the accept (:func:`may_apply`), from what
holds at that moment; the page's own word is not asked (invariants 8 and 12).

A level ends with its lease, at Lock and at a start of the server (the file goes), and when its grant is revoked, paused or past its life, or
the cap falls below it. :func:`sweep` removes such a row and records the fall; reading never depends on the sweep having run.

The page sends the same body to choose a level and to keep one. ``renew`` tells them apart: a renewal extends a live lease of that page at
that level and never creates one (ruled 2026-12-12), so a Stop, a Pause, a restart or another page's take-over is not undone by the holder.
"""
from __future__ import annotations

import os

from annzarro.server import atomic_store
from annzarro.server.policy import agents as settings

from . import activity, grants, owner, store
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
    return cached(path(config), {}).get()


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
    return None


def of(config, grant) -> dict:
    """``{"level", "level_page", "max_level"}``: the level in force now; without a configuration (no server to hold one) Ask."""
    if config is None:
        return {"level": "ask", "level_page": None, "max_level": "ask"}
    row = _rows(config).get(grant["id"])
    held = row is not None and _ended(config, store.read(config), grant["id"], row, grants.clock()) is None
    return {"level": row["level"] if held else "ask", "level_page": row["page"] if held else None, "max_level": max_level(config)}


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
    replace = proposal["mode"] != "add"
    if replace and row["level"] != "change":
        return False, "mode"
    if replace and proposal["has_subset"]:
        return False, "subset"                # the cells shown are the user's: any "subset" key asks
    count = proposal["tiles"] if replace else len(proposal["panels"])
    if not proposal.get("counted") or not count:
        return False, "level_ask"             # a count that is not the set's own, or zero, never means few enough
    if count > MAX_UNASKED_PANELS:
        return False, "too_many_panels"
    return True, None


# ---- changes ----------------------------------------------------------------------------------------------------------------

def _update(config, mutate):
    """``mutate(rows)`` under the file's lock; written only when it changed something."""
    where = path(config)
    with atomic_store.locked(where):
        rows = atomic_store.read_json(where, {})
        before = {k: dict(v) for k, v in rows.items()}
        result = mutate(rows)
        if rows != before:
            atomic_store.write_json(where, rows)
        return result


def _record(config, grant, level, template, why=None, address=None):
    detail = {"level": level} if why is None else {"level": level, "why": why}
    activity.record(config, user=grant["user"], text=activity.phrase(template, name=grant["name"]), action="agent.level",
                    grant=grant["id"], agent=grant["name"], via="web", address=address, detail=detail)


def _remove(config, chosen) -> None:
    """Remove the rows ``chosen(data, gid, row, now)`` gives a reason for, and record each fall."""
    if not os.path.exists(path(config)):
        return
    data, now = store.read(config), grants.clock()
    if not any(chosen(data, gid, row, now) for gid, row in _rows(config).items()):
        return

    def mutate(rows):
        gone = [(gid, chosen(data, gid, row, now)) for gid, row in rows.items()]
        for gid, why in gone:
            if why:
                del rows[gid]
        return [(gid, why) for gid, why in gone if why]
    for gid, why in _update(config, mutate):
        grant = data["grants"].get(gid)
        if grant is not None:
            _record(config, grant, "ask", FELL, why)


def sweep(config) -> None:
    """Every level that ended by itself goes, with its records."""
    _remove(config, lambda data, gid, row, now: _ended(config, data, gid, row, now))


def drop_user(config, user, why) -> None:
    """Every level of ``user`` goes (Lock)."""
    _remove(config, lambda data, gid, row, now: why if data["grants"].get(gid, {}).get("user") == user else None)


def drop_all(config) -> None:
    """At a start and at a clean stop of the server."""
    try:
        os.unlink(path(config))
    except OSError:
        pass


def stamp(config):
    """For ``GET state``'s tag: a level that lapsed is swept first, so that its end is a change."""
    sweep(config)
    return atomic_store.stamp(path(config))


def choose(config, user, gid, level, page, renew=False, address=None) -> dict:
    """``POST grants/<id>/level``: the page chooses a level (``renew`` false) or keeps the one it holds (true). Returns the grant;
    ``GrantError`` for another's grant (404), one that is not allowed or paused (409) and a level above the cap (403)."""
    sweep(config)
    data, now = store.read(config), grants.clock()
    grant = grants.owned(data, user, gid)
    if level != "ask" and not renew:
        if grant["status"] != "allowed" or not grants.live(grant, now):
            raise grants.GrantError("not_allowed", 409)
        if grant["paused"] or data["paused"].get(user):
            raise grants.GrantError("paused", 409)
        if _rank(level) > _rank(max_level(config)):
            raise grants.GrantError("above_cap", 403)

    def mutate(rows):
        old = rows.get(gid)
        if level == "ask":
            rows.pop(gid, None)
            return None if old is None else "ask"
        if renew:
            if old is not None and (old["page"], old["level"]) == (page, level) and _ended(config, data, gid, old, now) is None:
                old["until"] = now + LEASE_S
            return None
        rows[gid] = {"level": level, "page": page, "until": now + LEASE_S}
        return None if old is not None and (old["page"], old["level"]) == (page, level) else level
    changed = _update(config, mutate)
    if changed:
        _record(config, grant, changed, ASKS_AGAIN if changed == "ask" else TEXT[changed], address=address)
    return grant
