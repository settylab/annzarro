"""No dataset's disk is asked under the lock of an agents' store.

Every stop of every user waits for those locks, so a look at a dataset made while one is held, on a mount that hangs, would take the stops
from everybody. A function that looks (:func:`looks`) is therefore only answered, under such a lock, from what was asked before. A step that
asks something new (:func:`asked_outside`) lets the lock go, asks it with no lock held, and runs again. So the step may run more than once
before its write: it changes only what it is given, and nothing on disk before its last look.

The stops that hang on no disk are Pause and Revoke, of one agent or all, and level Ask: each is written before any question. To take a
dataset away, to keep one out and to set the images of one dataset ask first which dataset is meant, so those wait where its disk does.

A step may run more than once, and what a run writes in a second store stays when the run is given up, so the next one finds it done. A
step that writes a second store therefore gathers what each run changed, outside the step, and goes by that.

A look made in another thread does not know of the step it is for, and would ask the disk under its lock. So a mechanism that asks in a
thread of its own goes inside a function marked here, never around it."""
from __future__ import annotations

import contextlib
import contextvars
import functools
import os

from flask import current_app, has_app_context

from .. import atomic_store

#: what the step under way was told, ``{question: (answer, error)}``; None where no lock is held
_told: contextvars.ContextVar = contextvars.ContextVar("annzarro_told_under_lock", default=None)
#: the runs of one step before it is given up: more than the questions a step has, unless what it looks at keeps changing
MOST = 5000
#: what :func:`ahead` found, for the steps within it
_ready: contextvars.ContextVar = contextvars.ContextVar("annzarro_asked_ahead", default=None)


@contextlib.contextmanager
def ahead():
    """A look made within, with no lock held, is kept for the steps within: what a caller knows its step will ask is so asked once, and
    the step takes its lock once for it instead of once for each question. One within another keeps to the outer one's answers."""
    if _ready.get() is not None:
        yield
        return
    token = _ready.set({})
    try:
        yield
    finally:
        _ready.reset(token)


class _NotAsked(BaseException):
    """Not an ``Exception``: nothing between the look and the lock may take it for a failure of the disk."""

    def __init__(self, key, question):
        super().__init__(key)
        self.key, self.question = key, question


def _rights(user=None) -> tuple:
    """What an answer of a look holds for, besides what was asked: who may read what, as the two files say that hold it, and what ``user`` is
    now. Where that changed, nothing that was told before counts, and it is asked anew."""
    from annzarro.server import access
    from annzarro.server.admin import overlay
    config = current_app.config if has_app_context() else None
    if config is None:
        return ()
    files = atomic_store.stamp(overlay.path(config)), atomic_store.stamp(access._watcher(config).path)
    return files + ((access.is_restricted(user), access._is_admin(user)) if user else ())


def looks(function=None, *, config=True, user=False):
    """Mark a function that looks at a dataset's disk, ``function(config, ...)`` or with ``config=False`` ``function(path)``. What it is
    asked about are texts and numbers: anything else would not tell two questions apart, and is refused. ``user``: the second argument is
    the user the answer is for."""
    def mark(function):
        @functools.wraps(function)
        def asked(*args):
            told, ready = _told.get(), _ready.get()
            if told is None and ready is None:
                return function(*args)
            question = args[1:] if config else args
            if not all(a is None or isinstance(a, (str, int, os.PathLike)) for a in question):
                raise TypeError(f"{function.__qualname__} is asked about more than texts: {question!r}")
            key = (function.__module__, function.__qualname__, question, _rights(args[1] if user else None))
            if told is None:
                if key not in ready:
                    if ("failed", key) in ready:            # asked once, as any other: else a pass that meets it never settles
                        raise ready["failed", key]
                    ready[None] = ready.get(None, 0) + 1        # how often the disk was asked
                    if has_app_context():
                        from annzarro.server import access
                        access.ask_anew()           # what is kept under these rights is answered by them, not by what was told before
                    try:
                        ready[key] = (function(*args), None)
                    except Exception as error:
                        ready["failed", key] = error        # kept apart: a step under a lock asks a failed look anew
                        raise
                return ready[key][0]
            if key not in told:
                raise _NotAsked(key, lambda: function(*args))
            answer, error = told[key]
            if error is not None:
                raise error
            return answer
        return asked
    return mark if function is None else mark(function)


def settled(reckon, stands, most=5):
    """``(True, reckon())`` from a pass that put no new question to the disk, so that all it read besides was read after the disk had said
    its last; ``reckon`` is begun anew up to ``most`` times, with what the disk has said kept, and each time with the rights read anew.
    What ``stands(value)`` says is a refusal ends the passes at once: no later one gives it back. ``(False, ...)`` where each pass asked
    anew."""
    from annzarro.server import access
    with ahead():
        kept = _ready.get()
        for again in range(most):
            if has_app_context():
                access.ask_anew()           # a request remembers what it was told of rights
            before = kept.get(None, 0)
            value = reckon()
            if stands(value) or again and kept.get(None, 0) == before:
                return True, value
        return False, value


def asked_outside(step):
    """``step()``, which takes a lock of an agents' store: its looks at a dataset are made before, with none held. A step within a step
    (another store's lock, taken under the first) hands its question to the outermost one, which lets both locks go."""
    if _told.get() is not None:
        return step()
    told = dict(_ready.get() or ())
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


# The bare questions of a path. What a grant or the clock says is reckoned above them, anew in every run of a step.
@looks(config=False)
def realpath(path) -> str:
    return os.path.realpath(path)


@looks(config=False)
def exists(path) -> bool:
    return os.path.exists(path)


@looks(config=False)
def lexists(path) -> bool:
    return os.path.lexists(path)
