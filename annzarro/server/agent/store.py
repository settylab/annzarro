"""The grant store ``<state_dir>/agents.json`` (amendment 1, "Who is who"): grants, token index, pairing codes (as slow hashes), invitations.

Written through ``atomic_store`` (a lock, a rename, mode 0600), so every worker sees a change; read through ``files.cached`` (one
``stat`` per request, and a fresh read while the file is young, so a revoked token is dead everywhere at once). Every change is a
read-modify-write under the store's lock: the compare-and-swap that keeps two tabs from both deciding. A change that changes nothing
writes nothing.

**Lock order.** A step that needs two files takes their locks in this order and never in the other: ``proposals.json`` or ``renders.json``,
then this store, then ``run/levels.json`` (a level is judged and written under both, :mod:`.levels`). Separately, ``run/handshake.json``, then
``run/owner-tokens.json`` (:mod:`.owner`).
"""
from __future__ import annotations

import copy
import json
import os
from contextlib import contextmanager

from annzarro.server import atomic_store
from . import forms, grants, key_grants
from .files import cached
from .instance import state_dir
from . import outside
from annzarro.utils import private_files

FILE = "agents.json"
EMPTY = {"version": 1, "grants": {}, "tokens": {}, "codes": {}, "paused": {}, "decided": {}, "quiet": {}}


def path(config) -> str:
    return str(state_dir(config) / FILE)


def stamp(config):
    return atomic_store.stamp(path(config))


def _filled(data):
    for key, value in EMPTY.items():
        data.setdefault(key, copy.deepcopy(value))
    for grant in data["grants"].values():
        if "name" in grant:
            grant["name"] = grants.shown(grant["name"])
    return data


def read(config) -> dict:
    """The store as it is now, with what the clock and the closed pages have ended. Treat it as read-only."""
    return key_grants.settled(config, _filled(cached(path(config), EMPTY, forms.GRANTS).get()), grants.clock())


def update(config, mutate):
    """``mutate(data)`` under the store's lock; what it returns is returned. If it raises or changes nothing, nothing is written, except
    where the refusal says that what was changed before it stands (``GrantError.keeps``). No dataset's disk is asked while the lock is
    held, so ``mutate`` may run more than once before the one write (:mod:`.outside`)."""
    return outside.asked_outside(lambda: _update(config, mutate))


def _update(config, mutate):
    """``mutate(data)`` under the store's lock; what it returns is returned. If it raises or changes nothing, nothing is written, except
    where the refusal says that what was changed before it stands (``GrantError.keeps``)."""
    directory = state_dir(config)
    if not directory.exists():
        private_files.makedirs(directory)

    with atomic_store.locked(path(config)):
        data = atomic_store.read_json(path(config), copy.deepcopy(EMPTY), forms.GRANTS)
        before = json.dumps(data, sort_keys=True)
        result = refusal = None
        try:
            result = mutate(key_grants.settle(config, _filled(data), grants.clock()))
        except Exception as error:
            if not getattr(error, "keeps", False):
                raise
            refusal = error
        if json.dumps(data, sort_keys=True) != before:
            atomic_store.write_json(path(config), data)
        if refusal is not None:
            raise refusal
        return result


@contextmanager
def held(config):
    """The store as it is now, under its lock: for a step in another file that must not pass a decision of the user. Read-only."""
    with atomic_store.locked(path(config)):
        yield key_grants.settle(config, _filled(atomic_store.read_json(path(config), copy.deepcopy(EMPTY), forms.GRANTS)), grants.clock())
