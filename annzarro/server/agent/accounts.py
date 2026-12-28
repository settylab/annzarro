"""An account that goes, or gets a new password, takes its agents with it (a grant ties one agent to one user; login on).

``AuthManager`` calls :func:`end_agents` after it has written the users table, in the server and on the command line alike, so
nothing here needs a Flask application: ``config`` is the flat server configuration (``state_dir``, ``user_file``). A server that
never had agents has no agent store, and then nothing is written. The tokens are refused also where this did not run
(:func:`.tokens.account_current`).
"""
from __future__ import annotations

import os

from annzarro.server import atomic_store
from annzarro.server.admin import audit, audit_max_mb, state_dir as admin_dir
from . import activity, grants, guides, proposals, renders, store, tokens, views

DRAWING_WHY = "The agent was revoked."
_CLEAN = {}       # {(agent store, user): what was looked at when nothing was left to purge}


def _audit(config, action, name, count) -> None:
    audit.append(admin_dir(config, create=True), actor="annzarro", addr=None, via="server", action=action, target=name,
                 detail={"agents": count}, max_mb=audit_max_mb(config))


def _drop_grant(data, grant) -> None:
    data["tokens"].pop(grant["token_hash"], None)
    del data["grants"][grant["id"]]


def _drop_code(data, user) -> None:
    data["codes"].pop(user, None)
    data.get("code_accounts", {}).pop(user, None)
    data.get("invitations", {}).pop(user, None)


def purge_strangers(config, user) -> None:
    """Delete what the stores hold under the key of a signed-in user for another account of that name: one removed by hand, or by a
    command that did not know this server's state directory, or a line written after the removal. Every page route asks first
    (``guard.page_guard``), and a new account writes nothing before it has asked one. Kept views of another account are not read
    (:mod:`.views`). Looks again only when a store changed."""
    if user == grants.OWNER or not os.path.exists(store.path(config)):
        return
    held = tokens.account_of(config, user)
    seen = (held, store.stamp(config), *(atomic_store.stamp(p(config)) for p in (activity.path, renders._path, proposals._path)))
    key = (store.path(config), user)
    if _CLEAN.get(key) == seen:
        return

    def stranger(record):
        return not tokens.same_account(config, user, record.get("account"))

    def stale(data):
        old = [g for g in data["grants"].values() if g["user"] == user and stranger(g)]
        account = data.get("code_accounts", {}).get(user)
        invited = data.get("invitations", {}).get(user)
        return old, user in data["codes"] and stranger({"account": account}) or invited is not None and stranger(invited)

    def end(data):
        old, code = stale(data)
        for grant in old:
            _drop_grant(data, grant)
        if code:
            _drop_code(data, user)
        if old or code:
            data["paused"].pop(user, None)
            data["decided"].pop(user, None)
            data["quiet"].pop(user, None)
        return len(old)
    count = store.update(config, end) if any(stale(store.read(config))) else 0
    renders.end_user(config, user, DRAWING_WHY, forget=True, which=stranger)
    proposals.forget_user(config, user, stranger)
    guides.forget_user(config, user, stranger)
    activity.forget(config, user, stranger)
    if count:
        _audit(config, "agent.account_purged", user[5:], count)
    _CLEAN[key] = seen


def end_agents(config, name, *, removed) -> None:
    """End every agent of the login user ``name`` and void their pairing code, in one update of the store; drop their kept views,
    stop their drawings and withdraw their pending proposals. With ``removed`` also delete what the store, the drawings, the
    proposals and the activity list held for the name, so that a later account of it starts empty."""
    if not os.path.exists(store.path(config)):
        return
    user = grants.user_key(name)
    now = grants.clock()

    def end(data):
        mine = [g for g in data["grants"].values() if g["user"] == user]
        live = sum(1 for g in mine if grants.live(g, now))
        ids = [g["id"] for g in mine]
        for grant in mine:
            if removed:
                _drop_grant(data, grant)
            elif grant["status"] not in ("denied", "revoked"):
                grants.revoke(data, user, grant["id"])
        _drop_code(data, user)
        if removed:
            data["paused"].pop(user, None)
            data["decided"].pop(user, None)
            data["quiet"].pop(user, None)
        return live, ids
    count, ids = store.update(config, end)
    views.drop(config, user)
    renders.end_user(config, user, DRAWING_WHY, forget=removed)
    detail = {"agents": count}
    if removed:
        proposals.forget_user(config, user)
        guides.forget_user(config, user)
        activity.forget(config, user)
        _audit(config, "agent.account_removed", name, count)
        return
    for gid in ids:
        proposals.end_for_grant(config, gid)
    if count:
        activity.record(config, user=user, text=f"Your password changed: {count} agent{'' if count == 1 else 's'} ended.",
                        action="agent.password_reset", via="server", actor="annzarro", detail=detail)
