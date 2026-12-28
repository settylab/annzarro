"""``Later`` on the page's notice of what waits: which agents it says nothing of for a while (DESIGN-one-control, section 13).

It is the user's own and holds in all their pages. It gives and takes nothing: no agent is told of it, no version moves by it, what waits still waits
and is counted at the button. All agents that wait to be allowed are quiet together, or whoever asks again would pass it. That an agent has connected
(``came``) is told apart from what it asks for (``agents``): only a ``Later`` on that very notice quiets it.
"""
from __future__ import annotations

FOR_S = 30 * 60


def _kept(data, user, now) -> dict:
    """The user's times that still run, of agents they still have."""
    row = data["quiet"].get(user) or {}
    return {"new": row["new"] if row.get("new", 0) > now else 0,
            **{kind: {gid: until for gid, until in row.get(kind, {}).items() if until > now and data["grants"].get(gid, {}).get("user") == user}
               for kind in ("agents", "came")}}


def later(data, user, now, *, agents=(), came=(), new=False):
    mine = {gid for gid, grant in data["grants"].items() if grant["user"] == user}
    row, until = _kept(data, user, now), now + FOR_S
    row["agents"].update(dict.fromkeys(mine.intersection(agents), until))
    row["came"].update(dict.fromkeys(mine.intersection(came), until))
    if new:
        row["new"] = until
    data["quiet"][user] = row


def end(data, user):
    """The user opened the panel."""
    data["quiet"].pop(user, None)


def told(data, user, now) -> dict:
    """``state.quiet``: whom the page says nothing of now."""
    row = _kept(data, user, now)
    return {"agents": sorted(row["agents"]), "came": sorted(row["came"]), "new": bool(row["new"])}
