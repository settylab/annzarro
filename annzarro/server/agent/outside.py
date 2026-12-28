"""No dataset's disk is asked under the lock of an agents' store.

Every stop of every user waits for those locks, so a look at a dataset made while one is held, on a mount that hangs, would take the stops
from everybody. A function that looks (:func:`looks`) is therefore only answered, under such a lock, from what was asked before. A step that
asks something new (:func:`asked_outside`) lets the lock go, asks it with no lock held, and runs again. So the step may run more than once
before its write: it changes only what it is given, and nothing on disk before its last look."""
from __future__ import annotations

import contextvars
import functools

from .. import atomic_store

#: what the step under way was told, ``{question: (answer, error)}``; None where no lock is held
_told: contextvars.ContextVar = contextvars.ContextVar("annzarro_told_under_lock", default=None)
#: the runs of one step before it is given up: more than the questions a step has, unless what it looks at keeps changing
MOST = 5000


class _NotAsked(BaseException):
    """Not an ``Exception``: nothing between the look and the lock may take it for a failure of the disk."""

    def __init__(self, key, question):
        super().__init__(key)
        self.key, self.question = key, question


def looks(function):
    """Mark ``function(config, ...)`` or ``function(path)`` as one that looks at a dataset's disk."""
    @functools.wraps(function)
    def asked(*args):
        told = _told.get()
        if told is None:
            return function(*args)
        key = (function.__module__, function.__qualname__, repr([a for a in args if not hasattr(a, "get")]))        # the config is not a question
        if key not in told:
            raise _NotAsked(key, lambda: function(*args))
        answer, error = told[key]
        if error is not None:
            raise error
        return answer
    return asked


def asked_outside(step):
    """``step()``, which takes a lock of an agents' store: its looks at a dataset are made before, with none held."""
    told = {}
    for _ in range(MOST):
        token = _told.set(told)
        try:
            return step()
        except _NotAsked as missing:
            key, question = missing.key, missing.question
        finally:
            _told.reset(token)
        try:
            told[key] = (question(), None)
        except Exception as error:              # the step meets it where it looked
            told[key] = (None, error)
    raise atomic_store.LockTimeout("what the agents' store is asked about kept changing")        # answered as busy: nothing was written
