"""
Runtime overrides: the overlay
------------------------------

``<state dir>/overlay.json`` holds what the admin interface changes while the
server runs, so the operator's YAML is never written::

    {"version": 1,
     "data_roots": [{"path": "/srv/atlases/lab2", "added_by": "alice", "added_at": "..."}],
     "policy": {...}}

Only the keys in ``OVERLAY_KEYS`` are honoured. ``data_roots`` is bounded by
the YAML: a root counts only while its real path is a directory inside the
real path of an entry of ``server.admin_data_roots``, checked again on every
read (a symlink swapped after the root was added, or a parent dropped from
the YAML, deactivates it). ``policy`` is the admin layer of the policy
registry; this module passes it through untouched.

Every worker notices a change by the file's stamp (``atomic_store.Watched``):
one ``stat`` per request, and it also sees edits made outside any worker.
A corrupt overlay fails closed: no overlay roots, an ERROR in the log, and
``status()`` says so; the YAML roots keep working.
"""

import os
import stat
from functools import partial

from annzarro.utils.real_place import lasting

from .. import atomic_store, disk_looks
from . import OVERLAY_KEYS, state_dir

FILE_NAME = "overlay.json"
VERSION = 1
#: chosen: how often a change of the data folders is begun again because the list changed meanwhile
TRIES = 5


def path(config):
    return os.path.join(state_dir(config), FILE_NAME)


def _default():
    return {"version": VERSION}


def _watcher(config):
    return atomic_store.watched(path(config), _default())


def load(config):
    """The overlay as parsed (read-only), ``{"version": 1}`` when missing or corrupt."""
    return _watcher(config).get()


def status(config):
    """``{"ok": bool, "error": str or None}``: whether the overlay file parsed."""
    watcher = _watcher(config)
    watcher.get()
    return {"ok": watcher.error is None, "error": watcher.error}


def data_roots(config):
    """The recorded roots (``[{path, added_by, added_at}]``), active or not."""
    roots = load(config).get("data_roots")
    if not isinstance(roots, list):
        return []
    return [r for r in roots if isinstance(r, dict) and isinstance(r.get("path"), str)]


def parents(config, unfollowed=None):
    """Real paths of ``server.admin_data_roots``."""
    from ..confinement import followed
    entries = config.get("admin_data_roots") or []
    return [followed(os.path.expanduser(p), unfollowed) for p in entries]


def resolve_roots(config):
    """Every recorded root with ``real``, ``active`` and, when not active,
    ``inactive_reason`` (``not_absolute``, ``missing`` or ``outside_parents``).
    ``unfollowed``: the errors of looks that could not tell where it lies.

    Resolved on every call, memoised for one Flask request."""
    memo = None
    try:
        from flask import g, has_request_context
        if has_request_context():
            memo = g.__dict__.setdefault("_overlay_roots", {})
            if id(config) in memo:
                return memo[id(config)]
    except ImportError:
        pass
    from ..confinement import followed, is_inside
    above = []
    allowed = parents(config, above)
    out = []
    for entry in data_roots(config):
        item = dict(entry)
        raw = entry["path"]
        if not os.path.isabs(raw):
            item.update(real=None, active=False, inactive_reason="not_absolute")
        else:
            doubts = item["unfollowed"] = list(above)
            real = item["real"] = followed(raw, doubts)
            if not _is_dir(real, doubts):
                item.update(active=False, inactive_reason="missing")
            elif not is_inside(real, allowed):
                item.update(active=False, inactive_reason="outside_parents")
            else:
                item["active"] = True
        out.append(item)
    if memo is not None:
        memo[id(config)] = out
    return out


def each_root(config):
    """For ``confinement.first_holds``: every recorded root as it is written, and what gives its real path where it counts now, as
    :func:`resolve_roots` judges it. No folder is looked at before that is asked. What cannot be a path spoils the whole list, as there."""
    from ..confinement import first_holds, followed_or_silent as followed
    above = [os.path.expanduser(p) for p in config.get("admin_data_roots") or []]
    added = [entry["path"] for entry in data_roots(config) if os.path.isabs(entry["path"])]
    if any(b"\0" in os.fsencode(one) for one in above + added):
        raise ValueError("a data folder's path holds a zero byte")

    def judged(raw):
        real = followed(raw)
        return real if _is_dir(real, []) and first_holds((real, os.path.realpath(real)), [(one, partial(followed, one)) for one in above]) else None
    return [(raw, partial(judged, raw)) for raw in added]


def _is_dir(path, unfollowed):
    """``os.path.isdir(path)``; an error that is no answer goes into ``unfollowed``."""
    try:
        return disk_looks.ask("folder", path, lambda: stat.S_ISDIR(os.stat(path).st_mode))
    except (FileNotFoundError, NotADirectoryError, ValueError):
        return False
    except OSError as exc:
        if not lasting(exc):
            unfollowed.append(exc)
        return False


def active_data_roots(config, unfollowed=None):
    """Real paths of the overlay roots that count now; the errors of looks that could not tell go into the list ``unfollowed``."""
    roots = resolve_roots(config)
    if unfollowed is not None:
        unfollowed.extend(exc for r in roots for exc in r.get("unfollowed", ()))
    return [r["real"] for r in roots if r["active"]]


def policy(config):
    """The admin layer of the policy registry, exactly as stored ({} if none)."""
    layer = load(config).get("policy")
    return layer if isinstance(layer, dict) else {}


def update(config, mutate):
    """Change the overlay under its lock: ``mutate(overlay)`` edits the dict
    (only ``OVERLAY_KEYS`` may be added or changed; other keys are kept as
    they are) and may return a value. Raises if the file is corrupt rather
    than replace it.

    ``mutate`` looks at no data folder: the file is held, and every setting
    of the site is saved into the same one. What a change needs to know of
    them is asked before."""
    os.makedirs(state_dir(config, create=True), exist_ok=True)
    watcher = _watcher(config)

    def apply(data):
        before = {k: v for k, v in data.items() if k not in OVERLAY_KEYS}
        result = mutate(data)
        if {k: v for k, v in data.items() if k not in OVERLAY_KEYS} != before:
            raise ValueError("the overlay only takes the keys " + ", ".join(OVERLAY_KEYS))
        data["version"] = VERSION
        return result

    try:
        return atomic_store.update_json(path(config), apply, _default())
    finally:
        watcher.invalidate()
        try:
            from flask import g, has_request_context
            if has_request_context():
                g.__dict__.pop("_overlay_roots", None)
        except ImportError:
            pass
