"""An account that goes, or gets a new password, takes its agents with it (a grant ties one agent to one user; login on).

``AuthManager`` calls :func:`end_agents` after it has written the users table, in the server and on the command line alike, so
nothing here needs a Flask application: ``config`` is the flat server configuration (``state_dir``, ``user_file``). A server that
never had agents has no agent store, and then nothing is written. The tokens are refused also where this did not run
(:func:`.tokens.account_current`).
"""
from __future__ import annotations

import os

from annzarro.server.admin import audit, audit_max_mb, state_dir as admin_dir
from . import activity, grants, proposals, renders, store, views

DRAWING_WHY = "The agent was revoked."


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
                data["tokens"].pop(grant["token_hash"], None)
                del data["grants"][grant["id"]]
            elif grant["status"] not in ("denied", "revoked"):
                grants.revoke(data, user, grant["id"])
        data["codes"].pop(user, None)
        if removed:
            data["paused"].pop(user, None)
        return live, ids
    count, ids = store.update(config, end)
    views.drop(config, user)
    renders.end_user(config, user, DRAWING_WHY, forget=removed)
    detail = {"agents": count}
    if removed:
        proposals.forget_user(config, user)
        activity.forget(config, user)
        audit.append(admin_dir(config, create=True), actor="annzarro", addr=None, via="server", action="agent.account_removed",
                     target=name, detail=detail, max_mb=audit_max_mb(config))
        return
    for gid in ids:
        proposals.end_for_grant(config, gid)
    if count:
        activity.record(config, user=user, text=f"Your password changed: {count} agent{'' if count == 1 else 's'} ended.",
                        action="agent.password_reset", via="server", actor="annzarro", detail=detail)
