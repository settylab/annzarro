"""Which dataset an agent's grant names, and whether it still may be read (amendment 1: the user's access and less).

``resolve`` turns what a page or an agent wrote into the real path of a dataset this server may open for ``user`` through an agent, or
None. It is the one place both Allow and every tool ask, so the answer cannot differ between them. An agent never gets more than the
signed-in user: a dataset outside the data directories is refused even for an administrator, a restricted user keeps their grants,
and remote stores are not reachable by agents in M2.
"""
from __future__ import annotations

import os

from annzarro.agent.describe import label

from annzarro.core.remote import is_remote_path
from annzarro.server import access, confinement
from annzarro.server.policy import agents as settings


def resolve(config, user_name, text):
    """The real path of dataset ``text`` for the user ``user_name`` (None where login is off), or None when an agent may not use it."""
    if not isinstance(text, str) or not text or len(text) > 1000 or "\x00" in text or is_remote_path(text) or "://" in text:
        return None
    data_dir = config.get("data_dir")
    from annzarro.utils.paths import default_data_dir
    base = data_dir or str(default_data_dir())
    real = os.path.realpath(os.path.join(base, os.path.expanduser(text)))
    if not os.path.exists(real):
        return None
    if not confinement.is_inside(real, confinement.allowed_roots(config)):      # always: even where the server itself is not confined
        return None
    if user_name is not None and not access.may_read(user_name, real):
        return None
    return real


def named_in_grant(config, user_name, grant, text):
    """The grant's own name of the dataset ``text`` when it is one of the grant's and the user can still read it, else None. Records
    and answers name a dataset by this, never by what a caller wrote (M2-CONTRACT 3h item 6, C3)."""
    real = resolve(config, user_name, text)
    if real is None:
        return None
    for named in grant["datasets"]:
        if resolve(config, user_name, named) == real:
            return named
    return None


def in_grant(config, user_name, grant, text):
    """The real path of ``text`` when it is one of the grant's datasets and the user can still read it, else None."""
    real = resolve(config, user_name, text)
    if real is None:
        return None
    for named in grant["datasets"]:
        if resolve(config, user_name, named) == real:
            return real
    return None


def values_allowed(config, grant, name) -> bool:
    """Whether this agent may learn data values of the dataset its grant calls ``name``: ``agent.values`` and the grant's scope. Without it
    a panel set is checked without looking a focused cell up, which would answer "is there a cell of this name" (L24)."""
    return bool(settings.setting(config, "agent.values")) and bool((grant.get("scopes") or {}).get(name, {}).get("values"))


def missing_set(real, document):
    """The names (labels) of the sets the dataset stores when ``document`` asks for one it does not have (``dataset:NAME``, or the
    default where there is none); None when the set is there, is a document, or the listing cannot be read (the check then says so).
    A name the dataset's maker chose is answered as a whole value, never inside a sentence (M2-CONTRACT 3h item 6, C2)."""
    if document is not None and not (isinstance(document, str) and document.startswith("dataset:")):
        return None
    from annzarro.headless.errors import InputError
    from annzarro.headless.sources import list_panel_sets
    try:
        sets = list_panel_sets(real)
    except InputError:
        return None
    wanted = None if document is None else document[len("dataset:"):]
    there = any(s["default"] for s in sets) if wanted is None else any(wanted in (s["key"], s["name"]) for s in sets)
    return None if there else [label(s["name"]) for s in sets][:100]

