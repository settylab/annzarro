"""Asking a disk that may not answer: the question goes to a thread of its own, and who asked waits for it a few seconds.

A folder on storage that is gone holds whoever looks at it for as long as the system likes. So a look that may meet one is
made by :func:`ask`: without an answer in time it raises :class:`Silent`, an ``OSError`` that is no lasting answer
(``utils/real_place.py``), and the thread waits on alone. While it is out, nobody else waits for the same thing: they hear
``Silent`` at once. As it comes back the next one asks anew, so nothing has to be restarted. Nor where it never comes back, for
another disk was put in the place of the dead one: a look that is out for a minute is joined by nobody, the next one asks anew.

What the same request has had an answer to is asked directly, without a thread. Never what another request had: on a busy server
every request of that moment would then wait for a disk that has just gone. No answer is kept.
"""
import contextlib
import errno
import os
import queue
import threading
import time
from functools import partial

from flask import current_app, g, has_app_context

#: So long a look is waited for
ANSWER_S = 3.0
#: A request that has waited that long for one of them waits so long for each further one: it may name many folders of one dead disk
FURTHER_S = 0.3
#: With so many threads out, the folder of a path is asked before the path: whatever lies in a silent one, made-up names too, costs one look
MOST_OUT = 64
#: So long a look is joined by the next who ask; with n of them out for the same question, n times as long: a disk that is asked all day
#: and never answers holds 54 threads for a question, after a week 142
JOINED_S = 60.0
#: So many threads are kept for the next looks: to start one costs more than a look at a sound disk
KEPT = 8


class Silent(OSError):
    """The disk did not answer in time: nothing is known now."""

    def __init__(self, path):
        super().__init__(errno.ETIMEDOUT, "The storage does not answer", path)


class _Look:
    def __init__(self, before):
        self.began, self.done = time.monotonic(), threading.Event()
        self.turn = before.turn + 1 if before else 1
        self.said = self.failed = None

    def joined(self):
        return time.monotonic() - self.began < JOINED_S * self.turn


_lock = threading.Lock()
_out = {}           # what is asked -> its last _Look, while that is out
_all = set()        # every _Look that is out
_idle = []          # of each kept thread the queue it waits at


def _forked():
    """A fork takes no thread along, and may have come while one held the lock."""
    global _lock
    _lock = threading.Lock()
    _idle.clear()
    _out.clear()
    _all.clear()


if hasattr(os, "register_at_fork"):
    os.register_at_fork(after_in_child=_forked)


def answered(key) -> bool:
    """Whether this request has had an answer to ``key``."""
    return has_app_context() and key in g.get("_disk_answered", ())


def waited_in_vain() -> bool:
    """Whether a look of this request had no answer: what was made of it is not the whole."""
    return has_app_context() and bool(g.get("_disk_silent"))


def oldest(now):
    """When the oldest look began whose answer this request has taken, or ``now``: what is made of the answers is as old as that."""
    return min(now, g.get("_disk_oldest", now)) if has_app_context() else now


def begin(what, path, question):
    """Start the look :func:`ask` waits for, and wait for nothing: several that are begun together cost the seconds of one."""
    key, folder = (what, path), os.path.dirname(path)
    with _lock:
        one, now = _out.get(key), time.monotonic()
        crowded = sum(now - each.began >= ANSWER_S for each in _all) >= MOST_OUT
    if crowded and not (one and one.joined()) and folder not in ("", path):
        ask("above", folder, partial(os.path.exists, folder))
    with _lock:
        one = _out.get(key)
        if one is None or not one.joined():
            one = _out[key] = _Look(one)
            _all.add(one)
            app = current_app._get_current_object() if has_app_context() else None
            try:
                if _idle:
                    jobs = _idle.pop()
                else:
                    jobs = queue.SimpleQueue()
                    threading.Thread(target=_work, args=(jobs,), daemon=True, name="annzarro-disk").start()
            except RuntimeError:        # no thread to be had
                del _out[key]
                _all.discard(one)
                raise Silent(path) from None
            jobs.put((key, one, question, app))
    return one


def ask(what, path, question, seconds=None):
    """What ``question()`` gives (or raises), asked of the disk ``path`` lies on; :class:`Silent` without an answer in ``seconds``.

    Who asks for the same ``what`` meanwhile shares the answer (so each ``what`` is the name of one question), and waits no longer than those seconds from its beginning."""
    seconds = ANSWER_S if seconds is None else seconds
    if answered((what, path)):
        return question()
    one = begin(what, path, question)
    if waited_in_vain():
        seconds = min(seconds, FURTHER_S)
    if not one.done.wait(max(0.0, one.began + seconds - time.monotonic())):
        if has_app_context():
            g._disk_silent = True
        raise Silent(path)
    if has_app_context():
        g.setdefault("_disk_answered", set()).add((what, path))
        g._disk_oldest = oldest(one.began)
    if one.failed is not None:
        raise one.failed
    return one.said


def stands(path):
    """Whether the disk of ``path`` answers, be it that nothing is there: asked for each entry of a list, so that one does not hold the others."""
    try:
        ask("entry", path, partial(os.path.exists, path))
    except Silent:
        return False
    return True


def _work(jobs):
    kept = True
    while kept:
        key, one, question, app = jobs.get()
        try:
            with app.app_context() if app else contextlib.nullcontext():
                one.said = question()
        except Exception as exc:        # noqa: BLE001  (raised where it was asked)
            one.failed = exc
        with _lock:
            _all.discard(one)
            if _out.get(key) is one:        # a later one may be out
                del _out[key]
            kept = len(_idle) < KEPT
            if kept:
                _idle.append(jobs)
        one.done.set()
        del key, one, question, app
