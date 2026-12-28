"""The form of each file of the agents' state, looked at where the file is read (``atomic_store.read_json(form=)``), so that a start and the running
server refuse the same files with the same words. A form names only what every row has had since there are agents; whatever else a row holds is let be."""
from __future__ import annotations

NUMBER = (int, float)
OR_NONE = type(None)


def _fits(value, kind) -> bool:
    """Whether ``value`` is of ``kind``: a type or several, ``[kind]`` a list of such, ``{"field": kind}`` an object that has these fields, or a
    :class:`Rows`."""
    if isinstance(kind, Rows):
        return isinstance(value, dict) and all(_fits(row, kind.kind) for row in value.values())
    if isinstance(kind, list):
        return isinstance(value, list) and all(_fits(row, kind[0]) for row in value)
    if isinstance(kind, dict):
        return isinstance(value, dict) and all(name in value and _fits(value[name], one) for name, one in kind.items())
    return isinstance(value, kind) and (bool in _all(kind) or not isinstance(value, bool))          # to Python a bool is a number too


def _all(kind) -> tuple:
    return kind if isinstance(kind, tuple) else (kind,)


class Rows:
    """An object of rows of one kind, by their names."""

    def __init__(self, kind):
        self.kind = kind


def whole(**parts):
    """The check of a file that is an object and holds each of ``parts``, where it is there, in its kind. Raises ``TypeError``."""
    def look(data):
        if not isinstance(data, dict):
            raise TypeError("not an object")
        for name, kind in parts.items():
            if name in data and not _fits(data[name], kind):
                raise TypeError(f"{name} is not in its form")
    return look


def rows_of(kind):
    """The check of a file that is itself an object of rows."""
    def look(data):
        if not _fits(data, Rows(kind)):
            raise TypeError("not in its form")
    return look


_ROW = {"id": str, "user": str, "grant": str, "dataset": str, "status": str, "created_ts": NUMBER}

#: the parts of ``agents.json`` that go with a user who is gone: an account that ended, a visitor who left. What goes another way, and what is no user's,
#: is named in tests/server/test_agent_store_parts.py.
OF_A_USER = ("paused", "decided", "quiet")
GRANTS = whole(grants=Rows({"id": str, "user": str, "name": str, "status": str, "created_ts": NUMBER, "expires_ts": NUMBER, "datasets": [str], "see_view": bool,
                            "scopes": Rows(dict), "paused": bool, "token_hash": (str, OR_NONE)}),
               tokens=Rows(str), codes=Rows(dict), paused=Rows(bool), decided=Rows(NUMBER), quiet=Rows({"new": NUMBER, "agents": Rows(NUMBER), "came": Rows(NUMBER)}), invitations=Rows({"live": [dict]}))
PROPOSALS = whole(proposals=Rows({**_ROW, "expires_ts": NUMBER, "bytes": NUMBER, "reviewing_until": (*NUMBER, OR_NONE), "results": dict}))
GUIDES = whole(guides=Rows({**_ROW, "expires_ts": NUMBER, "steps": list}))
DRAWINGS = whole(requests=Rows({**_ROW, "bytes": NUMBER, "panels": list, "results": Rows(dict)}), hourly=Rows(list))
ACTIVITY = whole(records=[{"seq": NUMBER, "user": str, "text": str, "grant": (str, OR_NONE)}], next=NUMBER)

# what every start makes anew
LEVELS = rows_of({"level": str, "until": NUMBER})
PAGES = rows_of(Rows({"opened": NUMBER, "gone": (*NUMBER, OR_NONE), "loads": Rows({"seen": NUMBER, "bye": (*NUMBER, OR_NONE), "byes": NUMBER})}))
TOKENS = whole(tokens=[{"hash": str, "created": NUMBER}])
HANDSHAKE = whole(nonces=dict, keys=dict)
