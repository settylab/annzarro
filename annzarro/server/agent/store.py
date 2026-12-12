"""The grant store ``<state_dir>/agents.json`` (amendment 1, "Who is who"): grants, token index, pairing codes, wrong-try counts.

Written through ``atomic_store`` (a lock, a rename, mode 0600), so every worker sees a change; read through ``files.cached`` (one
``stat`` per request, and a fresh read while the file is young, so a revoked token is dead everywhere at once). Every change is a
read-modify-write under the store's lock: the compare-and-swap that keeps two tabs from both deciding.
"""
from __future__ import annotations

import copy
import os

from annzarro.server import atomic_store
from .files import cached
from .instance import state_dir

FILE = "agents.json"
EMPTY = {"version": 1, "grants": {}, "tokens": {}, "codes": {}, "attempts": {}, "paused": {}}


def path(config) -> str:
    return str(state_dir(config) / FILE)


def stamp(config):
    return atomic_store.stamp(path(config))


def _filled(data):
    for key, value in EMPTY.items():
        data.setdefault(key, copy.deepcopy(value))
    return data


def read(config) -> dict:
    """The store as it is now. Treat it as read-only."""
    return _filled(cached(path(config), EMPTY).get())


def update(config, mutate):
    """``mutate(data)`` under the store's lock; what it returns is returned. If it raises, nothing is written."""
    directory = state_dir(config)
    if not directory.exists():
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)

    def run(data):
        return mutate(_filled(data))
    return atomic_store.update_json(path(config), run, default=copy.deepcopy(EMPTY))
