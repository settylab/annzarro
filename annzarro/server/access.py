"""
Who may read which dataset, and the gate that fails closed
-----------------------------------------------------------

Every route declares what kind of data it serves, with ``@gate(kind)`` placed
directly under its ``@app.route``:

``public``
    No dataset data (the page shell, assets, login, config, the requester's
    own account).
``dataset``
    Every dataset path the request names is checked by :func:`enforce`
    (``?dataset_path=``, ``/datasets/<path>``, ``?dir=``).
``remote``
    A remote store URL (``zarr/url``) is checked.
``listing``
    A folder argument is checked by :func:`enforce`, and the entries the view
    returns go through :func:`filter_entries`.
``panelset``
    Panel sets; filtered or checked inside the view.
``admin``
    Admin only. The admin interface's views guard themselves; for the older
    ``status`` and ``cache/info`` a restricted user is refused here (403
    ``admin_only``), because they name the data directory and every cached
    dataset.

:func:`enforce` is a ``before_request`` hook registered right after
``confinement.enforce``, so it sees the final absolute path. A route that
declares no gate is answered :func:`not_found` for everyone and logged at
ERROR: a new endpoint can never be open by accident. The test in
``tests/server/test_data_access_matrix.py`` fails first.

A requester who may not read a path gets exactly the reply a nonexistent
store gets, decided before any filesystem access beyond ``realpath``, so
neither the status nor the body tells "not allowed" from "not there".

Invariant: a cache whose value spans datasets (any listing) is filtered per
requester AFTER the lookup, never answered unfiltered. Per-dataset caches,
ETags and 304s are reached only after this hook.

A denied folder answers as a missing one does on each listing route:
``directories/list`` and ``datasets/folder`` 404, while the legacy
``core/datasets?dir=`` answers 200 with an empty list, exactly as it does for
a directory that is not there.

The reply echoes the path the way the client spelled it (``spelled``), never
the resolved absolute path, so the server's layout is not disclosed.

Grants
------

``annzarro_admin/access.json`` (beside ``users.json``) is keyed by principal::

    {"version": 1,
     "principals": {"user:carol": {"restricted": true,
                                   "grants": [{"kind": "dir", "path": "/srv/atlases/pbmc"},
                                              {"kind": "store", "path": "/srv/data/bm.zarr"},
                                              {"kind": "remote", "path": "s3://lab-public/pbmc/"}],
                                   "policy": {...}}}}

No entry, or ``restricted`` absent or false, is the default: the user reads
everything the server's data directories hold, and the check is one lookup.
A restricted user reads only what an *active* grant covers; none means
nothing. :func:`principals_of` is the one place a later group layer would add
its principals. Admins are never restricted (``is_restricted_requester``).

Grants name paths; they are matched on REAL paths and compared exactly:

* a ``dir`` or ``store`` grant is resolved with ``realpath`` (and spelled the
  way the directory spells it, :func:`canonical_spelling`) every time
  ``access.json`` changes and at least every ``RESOLVE_TTL_S`` seconds, and is
  active only while that real path lies inside an allowed data directory;
* a request path is ``realpath``'d first, then it is covered when it, or any
  of its parents, is a granted real path. A symlink inside a granted folder
  that leads out is therefore NOT covered, a link to a granted store from
  outside is, and ``/data/a`` does not cover ``/data/ab``;
* a path is compared as ``realpath`` gives it and, when that does not match, as
  the directories spell it (:func:`canonical_spelling`, each substitution
  verified with ``samefile``). On a case-insensitive or normalising volume
  (APFS) a link or data directory written in another case therefore still
  reaches its granted store, while a name that is a different directory, or is
  not granted, is refused. The check is an allow-list: nothing is matched by
  folding strings;
* a ``remote`` grant is a URL prefix on a ``/`` boundary, inside
  ``remote_allowlist`` and only while remote stores are enabled.

A malformed entry restricts its user to nothing. An ``access.json`` that
cannot be read or parsed says nothing about WHO is restricted, so every
non-admin is answered 503 ``access_unavailable`` on the data routes until an
admin repairs it (:func:`unavailable_reply`); admins keep working.
"""

import contextlib
import logging
import os
import threading
import time
import unicodedata
import urllib.parse
from functools import partial

from flask import current_app, g, has_app_context, has_request_context, jsonify, request

from ..core.remote import _Prefix, get_remote_policy, is_remote_path, validate_remote_url
from . import atomic_store, confinement, disk_looks, permissions
from annzarro.utils.host_words import hw
from annzarro.utils.real_place import lasting, real_place

logger = logging.getLogger(__name__)

GATE_KINDS = ("public", "dataset", "remote", "listing", "panelset", "admin")

#: Kinds whose replies depend on who asks, so a shared cache must key on the cookie.
DATA_KINDS = ("dataset", "remote", "listing", "panelset")
#: The kinds whose routes read the paths a request names.
PATH_KINDS = ("dataset", "remote", "listing")

#: Extra argument that carries a path or URL, by endpoint (the rest is in confinement).
URL_ENDPOINTS = {"validate_zarr_url": "url"}
FOLDER_ENDPOINTS = {"list_dataset_folder": "folder", "list_dataset_search": "folder", "text_search": "folder"}


def gate(kind):
    """Declare the gate of a route; place it directly under ``@app.route``."""
    if kind not in GATE_KINDS:
        raise ValueError(f"unknown gate kind {kind!r}; one of {', '.join(GATE_KINDS)}")

    def declare_on(view):
        view._annzarro_gate = kind
        return view
    return declare_on


def declare(app, endpoint, kind):
    """Declare the gate of an endpoint that has no view of ours to decorate (Flask's ``static``)."""
    if kind not in GATE_KINDS:
        raise ValueError(f"unknown gate kind {kind!r}; one of {', '.join(GATE_KINDS)}")
    app.extensions.setdefault("annzarro_gates", {})[endpoint] = kind


def gate_of(app, endpoint):
    """The declared gate of ``endpoint``, or None."""
    declared = app.extensions.get("annzarro_gates", {}).get(endpoint)
    if declared:
        return declared
    return getattr(app.view_functions.get(endpoint), "_annzarro_gate", None)


#: Grant kinds, as stored.
GRANT_KINDS = ("dir", "store", "remote")

#: Seconds a user's grants stay resolved (``realpath``) before they are resolved again, so a
#: link re-pointed while the server runs cannot keep covering the old target for long.
RESOLVE_TTL_S = 2.0
#: chosen: seconds an administrator's view waits for the disks of the data folders
ANSWER_S = 3


def principals_of(user):
    """The principals whose entries of ``access.json`` apply to ``user``.

    Just the user. A group layer would add ``group:<name>`` for each group the
    user is in, here and nowhere else: the grants and the policy layer both
    ask this function.
    """
    return [f"user:{user}"]


# -- reading access.json ------------------------------------------------------------

_watchers = {}   # id(config): (config, watcher): finding the watcher resolves the file's real path, which a request must not repeat


def _watcher(config):
    # the file, its path and its watcher are slice S's (admin/settings.py): one store, one stamp
    hit = _watchers.get(id(config))
    if hit is not None and hit[0] is config:
        return hit[1]
    from .admin import settings
    watcher = settings._access_watcher(config)
    if len(_watchers) > 64:       # many short-lived configs (tests, the CLI): never grow without bound
        _watchers.clear()
    _watchers[id(config)] = (config, watcher)
    return watcher


def _read(config=None):
    """``(principals, error)``: the entries of ``access.json``, or why it cannot be trusted."""
    config = config or current_app.config
    # The same question as slice S's settings.access_store_state(config) (does the file parse?), asked of
    # the same watcher; that helper looks the watcher up by the file's real path on every call, which a
    # request must not pay (test_access_model.py keeps the two in step).
    watcher = _watcher(config)
    data = watcher.get()
    if watcher.error:
        return {}, watcher.error
    principals = data.get("principals") if isinstance(data, dict) else None
    if not isinstance(principals, dict):
        return {}, "access.json has no 'principals' object"
    return principals, None


def store_error(config=None):
    """Why ``access.json`` cannot be trusted (a sentence), or None when it can."""
    return _read(config)[1]


def _flag(entry):
    """Whether one principal's entry restricts. Only an absent, null or false flag does not."""
    if not isinstance(entry, dict):
        return True       # a malformed entry: unsure, so nothing
    flag = entry.get("restricted")
    return not (flag is None or flag is False)      # not `in (None, False)`: 0 == False


def is_restricted(user, config=None):
    """Whether ``user`` sees only granted datasets.

    False for no entry (the default), for ``restricted: false`` and for a
    missing user name. True when ``access.json`` is unreadable: whoever asks
    cannot be shown to be unrestricted. Callers skip admins first.
    """
    if not user:
        return False
    principals, error = _read(config)
    if error:
        return True
    return any(_flag(principals[name]) for name in principals_of(user) if name in principals)


def _is_admin(user):
    manager = getattr(current_app, "auth_manager", None)
    record = manager.get_user(user) if manager is not None else None
    return bool(record and record.is_admin)


# -- grants, resolved ------------------------------------------------------------------

def _fold(text):
    return unicodedata.normalize("NFC", text).casefold()


_names = {}          # (parent, name): (when, spelling): a directory that folds is listed once per RESOLVE_TTL_S, not per path
_names_lock = threading.Lock()


def _name_on_disk(parent, name):
    """``_spell(parent, name)``, remembered for ``RESOLVE_TTL_S`` seconds."""
    key = (parent, name)
    now = time.monotonic()
    hit = _names.get(key)
    if hit is not None and now - hit[0] < RESOLVE_TTL_S:
        return hit[1]
    spelled = _spell(parent, name)
    with _names_lock:
        if len(_names) > 8192:
            _names.clear()
        _names[key] = (now, spelled)
    return spelled


def _spell(parent, name):
    """``name`` spelled the way directory ``parent`` spells it.

    Only a directory that answers to another spelling of a name (APFS, or any
    case-insensitive or normalising mount) can hold it under a different
    spelling; on a case-sensitive one the name is returned as it is, after
    two failed lookups.
    """
    others = {name.swapcase(), unicodedata.normalize("NFC", name), unicodedata.normalize("NFD", name)} - {name}
    if not any(os.path.lexists(os.path.join(parent, other)) for other in others):
        return name
    try:
        names = os.listdir(parent)
    except OSError:
        return name
    if name in names:
        return name
    folded = _fold(name)
    for candidate in names:
        if _fold(candidate) == folded:
            try:
                if os.path.samefile(os.path.join(parent, candidate), os.path.join(parent, name)):
                    return candidate
            except OSError:
                continue
    return name


def canonical_spelling(path):
    """The real path of ``path``, each component spelled as its directory spells it.

    ``realpath`` follows links and removes ``..`` but leaves a case or
    Unicode variant as typed, so a grant written ``/Srv/Atlas`` would never
    equal the ``/srv/atlas/x.zarr`` a listing hands out. ``OSError`` where its place cannot be told.
    """
    real = real_place(path)
    out = os.sep
    for part in real.split(os.sep):
        if part:
            out = os.path.join(out, _name_on_disk(out, part))
    return out


def told_spelling(path):
    """:func:`canonical_spelling`, or ``disk_looks.Silent`` where the disk does not answer in time."""
    return disk_looks.ask("grant", path, partial(canonical_spelling, path))


def _inside(path, root):
    return path == root or path.startswith(root.rstrip(os.sep) + os.sep)


def _covers(allowed, prefix):
    """Whether remote prefix ``prefix`` lies inside the allowlist entry ``allowed``."""
    return (allowed.scheme == prefix.scheme and allowed.netloc == prefix.netloc
            and (prefix.path or "/").startswith(allowed.path or "/"))


def _resolve(grant, roots, policy):
    """One stored grant with ``real`` (or ``prefix``), ``active`` and, when not, ``reason``."""
    info = {"kind": None, "path": None, "real": None, "prefix": None, "active": False,
            "reason": "malformed", "name": None}
    if not isinstance(grant, dict):
        return info
    kind, path = grant.get("kind"), grant.get("path")
    info.update(kind=kind if isinstance(kind, str) else None, path=path if isinstance(path, str) else None,
                added_by=grant.get("added_by"), added_at=grant.get("added_at"))
    if kind not in GRANT_KINDS or not isinstance(path, str) or not path or "\x00" in path:
        return info
    if kind == "remote":
        try:
            prefix = _Prefix.parse(path)
        except ValueError:
            info["reason"] = "invalid_url"
            return info
        info.update(prefix=prefix, name=str(prefix))
        if not policy.enabled:
            info["reason"] = "remote_stores_disabled"
        elif policy.allowlist and not any(_covers(allowed, prefix) for allowed in policy.allowlist):
            info["reason"] = "outside_remote_allowlist"
        else:
            info.update(active=True, reason=None)
        return info
    if not os.path.isabs(path):
        info["reason"] = "not_absolute"
        return info
    try:
        real = told_spelling(path)
    except OSError as exc:
        _log_unfollowed(path, exc)
        info.update(reason="not_followed" if lasting(exc) else "folder_silent", unfollowed=exc)
        return info
    info.update(real=real, name=os.path.basename(real.rstrip(os.sep)) or real)
    if not any(_inside(real, root) for root in roots):
        info["reason"] = "outside_data_directories"
    else:
        info.update(active=True, reason=None)
    return info


class Grants:
    """The resolved grants of one user: what the gate and the listings read."""

    def __init__(self, resolved, unfollowed=(), former=()):
        self.all = resolved
        #: where the grants led that were taken away: they give nothing, and their names are no other grant's
        self.former = tuple(former)
        self.local = frozenset(g["real"] for g in resolved if g["active"] and g["kind"] != "remote")
        self.remote = tuple(g["prefix"] for g in resolved if g["active"] and g["kind"] == "remote")
        #: whether every look at a data folder (``unfollowed``: those that failed) and at a grant told where it lies; else the next may find more
        self.settled = not unfollowed and all(lasting(g["unfollowed"]) for g in resolved if g.get("unfollowed"))

    def names(self, path):
        """Whether ``path``, as it is written, is a grant or below one that is active, or whose folder does not answer. Gives nothing: only which words a refusal has."""
        text = os.path.abspath(os.path.expanduser(path))
        return any(_inside(text, os.path.abspath(own)) for g in self.all if g["active"] and g["kind"] != "remote" or g["reason"] == "folder_silent"
                   for own in (g["path"], g["real"]) if own)

    def allows_local(self, real):
        """Whether the real path ``real`` is a granted path or below one."""
        current = real
        while True:
            if current in self.local:
                return True
            parent = os.path.dirname(current)
            if parent == current:
                return False
            current = parent

    def allows_remote(self, url):
        try:
            parts = validate_remote_url(url)
        except ValueError:
            return False
        # a server may decode %2e%2e or read a backslash as a slash after the allowlist matched
        decoded = urllib.parse.unquote(parts.path)
        if "\\" in decoded or "." in decoded.split("/") or ".." in decoded.split("/"):
            return False
        return any(prefix.matches(parts) for prefix in self.remote)

    def active(self):
        """The active ``dir`` and ``store`` grants (dicts with ``real`` and ``name``), by name."""
        return sorted((g for g in self.all if g["active"] and g["kind"] != "remote"),
                      key=lambda g: (g["name"].lower(), g["real"]))


_resolved = {}   # user: (principals, overlay stamp, resolved at, Grants)


def _overlay_stamp(config):
    from .admin import overlay
    return atomic_store.stamp(overlay.path(config))


def _look_at_once(stored):
    """Begin the looks at the places of several grants together: on a silent disk they cost the seconds of one."""
    for grant in stored if len(stored) > 1 else ():
        path = grant.get("path") if isinstance(grant, dict) and grant.get("kind") in ("dir", "store") else None
        if isinstance(path, str) and os.path.isabs(path) and "\0" not in path and not disk_looks.answered(("grant", path)):
            with contextlib.suppress(disk_looks.Silent):
                disk_looks.begin("grant", path, partial(canonical_spelling, path))


def grants_of(user, config=None):
    """The :class:`Grants` of ``user`` (none for a malformed or unreadable file).

    Re-resolved when ``access.json`` or ``overlay.json`` (which can add or drop
    data directories) changed, and every ``RESOLVE_TTL_S`` seconds otherwise.
    Memoised for one request.
    """
    config = config or current_app.config
    memo = g.__dict__.setdefault("_access_grants", {}) if has_request_context() else None
    if memo is not None and user in memo:
        return memo[user]
    principals, error = _read(config)
    stamp = _overlay_stamp(config)
    now = time.monotonic()
    hit = _resolved.get(user)
    if hit and hit[0] is principals and hit[1] == stamp and now - hit[2] < RESOLVE_TTL_S:
        grants = hit[3]
    else:
        stored, former = [], []
        if not error:
            for name in principals_of(user):
                entry = principals.get(name)
                raw = entry.get("grants") if isinstance(entry, dict) else None
                if isinstance(raw, list):
                    stored.extend(raw)
                raw = entry.get("former") if isinstance(entry, dict) else None
                if isinstance(raw, list):
                    former += [one for one in raw if isinstance(one, str) and os.path.isabs(one)]
        failed = []
        roots = confinement.allowed_roots(config, failed)
        policy = get_remote_policy()
        _look_at_once(stored)
        grants = Grants([_resolve(grant, roots, policy) for grant in stored], failed, former)
        if grants.settled:      # else the next request asks again
            _resolved[user] = (principals, stamp, disk_looks.oldest(now), grants)
    if memo is not None:
        memo[user] = grants
    return grants


def may_read(user, path):
    """Whether ``user`` may read ``path``: a local path (``realpath`` is applied here, first) or a remote URL.

    An unrestricted user and an admin may; a restricted one only what an
    active grant covers. Anything this function cannot tell is refused; the gate has other words for it (:func:`not_now`).
    """
    may = may_read_or_not_known(user, path)
    if may is None and has_request_context():
        g.__dict__.setdefault("_access_not_known", set()).add(path)
    return may is True


def may_read_or_not_known(user, path):
    """:func:`may_read`, or None where that is not known just now. Who may read everything is asked no disk."""
    if not is_restricted(user) or _is_admin(user):
        return True
    if not isinstance(path, str) or not path or "\x00" in path:
        return False
    grants = grants_of(user)
    if is_remote_path(path):
        return grants.allows_remote(path)
    if "://" in path:
        return False      # file:// and the like are not paths of ours
    try:
        real = confinement.told(os.path.expanduser(path))
    except OSError as exc:
        _log_unfollowed(path, exc)
        return False if lasting(exc) else None
    refused = False if grants.settled else None
    if grants.allows_local(real):
        return True
    # ``realpath`` keeps the case and Unicode form a link's target text or the configured data
    # directory was written in, which a case-insensitive volume (APFS) opens just the same. The
    # grants are spelled as the directories spell them, so spell the path that way too before
    # refusing. Every substitution is verified with samefile, so an unrelated name never maps.
    try:
        spelled = _canonical_memo(real)
    except OSError as exc:
        _log_unfollowed(path, exc)
        return False if lasting(exc) else None
    if spelled == real or not grants.allows_local(spelled):
        return refused
    # The remembered spelling is only a hint: it may make a path match a grant, so the two are checked to be the
    # same file now, and a wrong or stale entry can cause a refusal but never an allow.
    try:
        both = f"{real} = {spelled}"
        return disk_looks.ask("same", both, partial(_same_where_it_exists, real, spelled))
    except disk_looks.Silent as exc:
        _log_unfollowed(path, exc)
        return None


def _same_where_it_exists(a, b):
    """Whether paths ``a`` and ``b`` (the same names, spelled differently) are the same file, comparing their deepest
    parents that exist: what lies below a granted store, folder or link may not be there yet, but only with the same names."""
    while not os.path.exists(a):
        parent_a, parent_b = os.path.dirname(a), os.path.dirname(b)
        if parent_a == a or parent_b == b or os.path.basename(a) != os.path.basename(b):
            return False      # a name that is not there is never re-spelled: only the same text is carried below
        a, b = parent_a, parent_b
    try:
        return os.path.samefile(a, b)
    except OSError:
        return False


def _canonical_memo(real):
    """``canonical_spelling(real)``, once per request."""
    memo = g.__dict__.setdefault("_access_canonical", {}) if has_request_context() else None
    if memo is not None and real in memo:
        return memo[real]
    spelled = told_spelling(real)
    if memo is not None:
        memo[real] = spelled
    return spelled


def display_path(user, real):
    """``real`` as a restricted ``user`` is shown it: from the name of the granted folder or store down.

    The directories above a grant are not theirs to learn.
    """
    from . import path_display
    kept = path_display.anchors_of(grants_of(user))
    best = real
    while best.rstrip(os.sep) not in kept:
        parent = os.path.dirname(best)
        if parent == best:
            return os.path.basename(real)
        best = parent
    best = best.rstrip(os.sep)
    return os.path.relpath(real, path_display.above(best, kept[best]) or os.sep)


# -- panel sets --------------------------------------------------------------------------

def _resolve_name(config, value):
    """A dataset path from a stored panel set as the readers see it: a relative one is in the data directory."""
    if is_remote_path(value) or "://" in value or os.path.isabs(os.path.expanduser(value)):
        return value
    data_dir = config.get("data_dir")
    return os.path.join(os.path.expanduser(data_dir), os.path.normpath(value)) if data_dir else value


def unreadable_dataset(user, data, config=None, sent=False):
    """The first of :func:`unreadable_datasets`, as the set spells it, else None."""
    return next((value for value, _, _ in unreadable_datasets(user, data, config, sent)), None)


def unreadable_datasets(user, data, config=None, sent=False, answers=None):
    """The datasets of the stored panel set ``data`` that ``user`` may not read: ``(as the set spells it, path, known)``. ``known`` is False where
    a disk did not tell; ``answers(path)`` (``confinement.answering``) is asked first where it is given, so that a list waits only so long.

    What opening the set would open must be readable. A path the set only
    remembers from another server (``datasetAbs``) counts only where it
    points inside this server's data directories, and not in a set of the
    user's own: they are never given it, so it must not change an answer.
    ``sent``: the set is what this request sent, whoever it says it belongs to. A name in such a set, or in the user's own,
    is read as one of theirs; a set of another user names its datasets as that user was shown them.

    Asked for a restricted user alone: nobody else is held to a list.
    """
    from . import path_display
    config = config or current_app.config
    named, hints, truncated = permissions.panelset_walk(data)
    if truncated:
        yield "(a panel set too large to check)", None, True       # a path past the bound is never looked at: not readable
        return
    own = sent or (isinstance(data, dict) and data.get("owner") == user)
    for value in named:
        name = value if is_remote_path(value) or not own else path_display.name_read(value)
        # a name of theirs may be the one a grant is shown by, as in every request
        path = None if name is None else (path_display.resolve(user, name) if own else None) or _resolve_name(config, name)
        may = False if path is None else _may_read_if_told(user, path, answers)
        if not may:
            yield value, path, may is not None
    if isinstance(data, dict) and data.get("owner") == user:
        return
    failed = []
    roots = confinement.allowed_roots(config, failed)
    for value in hints:
        if not is_remote_path(value) and "://" not in value:
            if answers and not answers(os.path.expanduser(value)):
                yield value, value, False
                continue
            try:
                real = confinement.told(os.path.expanduser(value))
            except OSError as exc:
                _log_unfollowed(value, exc)
                yield value, value, lasting(exc)
                continue
            # where a data folder is not told, neither is whether this lies in it
            if failed or any(_inside(real, root) for root in roots):
                may = _may_read_if_told(user, real, answers)
                if not may:
                    yield value, real, may is not None


def _may_read_if_told(user, path, answers):
    return None if answers and not is_remote_path(path) and not answers(path) else may_read_or_not_known(user, path)


def panelset_visible(user, data, owner=None):
    """Whether a restricted ``user`` may see the stored panel set ``data``: their own, or one whose datasets they can all read."""
    if owner is None and isinstance(data, dict):
        owner = data.get("owner")
    return (owner is not None and owner == user) or unreadable_dataset(user, data) is None


# -- writing access.json -----------------------------------------------------------------

class GrantError(ValueError):
    """A grant change that is refused; ``reason`` is a stable word for the caller."""

    def __init__(self, reason, message):
        super().__init__(message)
        self.reason = reason


def update_entry(config, user, mutate):
    """Change ``user``'s entry in ``access.json`` under the file's lock.

    ``mutate(entry)`` edits the entry (a dict) and may return a value. Fields
    it does not touch, such as the per-user ``policy`` slice S writes, are
    kept; an entry left empty is removed. Raises ValueError when the file is
    corrupt rather than replace it.
    """
    from .admin import settings, state_dir
    os.makedirs(state_dir(config, create=True), exist_ok=True)
    watcher = _watcher(config)
    name = principals_of(user)[0]

    def apply(data):
        principals = data.setdefault("principals", {})
        if not isinstance(principals, dict):
            raise ValueError("access.json: principals is not an object")
        entry = principals.get(name)
        if entry is not None and not isinstance(entry, dict):
            raise ValueError(f"access.json: the entry of {name} is not an object")
        entry = dict(entry or {})
        result = mutate(entry)
        if entry:
            principals[name] = entry
        else:
            principals.pop(name, None)
        data["version"] = settings.ACCESS_VERSION
        return result

    try:
        return atomic_store.update_json(settings.access_path(config), apply, settings._access_default())
    finally:
        watcher.invalidate()


def forget(config, user):
    """Drop everything ``access.json`` holds for a removed user (grants, flag and policy)."""
    def drop(entry):
        entry.clear()
    from .admin import settings
    if not os.path.exists(settings.access_path(config)):
        return
    update_entry(config, user, drop)


#: said by the command where :func:`rights_of_name` finds some: as an account is removed, and as one is made
RIGHTS_LEFT = "The access rights kept under '{}' could not be cleared. A new account of that name would have them."
RIGHTS_TAKEN_OVER = "Access rights are already kept under '{}', and the new account has them. Look at them (annzarro user access {} --show)."
RIGHTS_NOT_KNOWN = "The rights file cannot be read: an earlier account of this name may have left rights or limits. Look at this user's rights once it can be read."


def rights_of_name(user, config=None):
    """Whether something is kept under the name ``user`` (grants, restriction, settings of their own), whoever it was meant for; None where the
    file cannot be read. Nothing is cleared for a new account: one with no entry reads everything."""
    principals, error = _read(config)
    entry = principals.get(principals_of(user)[0], {}) if not error else None
    return None if error else not isinstance(entry, dict) or bool(set(entry) - {"former"})     # where a removed grant led gives and takes nothing


def entry_of(user, config=None):
    """The stored entry of ``user`` as a copy (``{}`` if none)."""
    principals, _ = _read(config)
    entry = principals.get(principals_of(user)[0])
    return dict(entry) if isinstance(entry, dict) else {}


def blank_note(path):
    """What is added where ``path`` names nothing and begins or ends with a blank, which nobody sees; "" for any other. It is never cut off:
    without it, it may be the name of something else."""
    return " This path begins or ends with a blank." if path != path.strip() else ""


def _must_answer(path):
    try:
        disk_looks.ask("press", path, partial(os.path.exists, path))
    except disk_looks.Silent:
        raise GrantError("not_known", f"{path} cannot be looked at now: its storage does not answer. Nothing was changed.") from None


def normalise_grant(config, kind, path):
    """``(kind, stored path)`` for a grant an admin asks for, or GrantError.

    ``kind`` is ``dir``, ``store``, ``remote`` or ``auto`` (a URL is remote, a
    store or ``.h5ad`` is a store, any other directory is a dir). A local path
    must exist and, once resolved, lie inside an allowed data directory; a
    remote URL must be inside ``remote_allowlist`` with remote stores enabled.
    The path is stored as written (made absolute), not resolved, so a link
    that is re-pointed later stops being covered if its target leaves the
    data directories.
    """
    if not isinstance(path, str) or not path.strip():
        raise GrantError("bad_path", "A grant needs a path.")
    if kind == "auto":
        kind = "remote" if is_remote_path(path) else None
    if kind == "remote" or (kind is None and is_remote_path(path)):
        try:
            prefix = _Prefix.parse(path)
        except ValueError as exc:
            raise GrantError("bad_path", str(exc))
        policy = get_remote_policy()
        if not policy.enabled or (policy.allowlist and not any(_covers(a, prefix) for a in policy.allowlist)):
            raise GrantError("remote_not_allowed", "That URL is not inside the server's remote allowlist.")
        return "remote", str(prefix)
    if kind not in (None, "dir", "store"):
        raise GrantError("bad_kind", f"A grant is a dir, a store or a remote prefix, not {kind!r}.")
    absolute = os.path.abspath(os.path.expanduser(path))
    _must_answer(absolute)
    if not os.path.exists(absolute):
        raise GrantError("not_found", f"{path} does not exist." + blank_note(path))
    try:
        real = canonical_spelling(absolute)
    except OSError:
        raise GrantError("not_known", f"Where {path} lies is not known now. Try again in a moment.") from None
    if not any(_inside(real, root) for root in confinement.allowed_roots(config)):
        raise GrantError("outside_data_roots", f"{path} is outside {hw('allDataFolders')}.")
    if kind is None:
        from .routes.dataset_folders import is_store_dir
        is_store = (os.path.isfile(real) and real.endswith(".h5ad")) or \
                   (os.path.isdir(real) and is_store_dir(real, os.path.basename(real)))
        kind = "store" if is_store else "dir"
    if kind == "dir" and not os.path.isdir(real):
        raise GrantError("not_a_directory", f"{path} is not a directory.")
    return kind, absolute


def add_grant(config, user, kind, path, actor=None, now=None):
    """Grant ``user`` a folder, a store or a remote prefix; the stored grant.

    Raises GrantError (``already_granted`` when that path is granted already).
    """
    from datetime import datetime
    kind, stored = normalise_grant(config, kind, path)

    def add(entry):
        grants = entry.setdefault("grants", [])
        if not isinstance(grants, list):
            raise ValueError("access.json: grants is not a list")
        if any(isinstance(g, dict) and g.get("path") == stored for g in grants):
            raise GrantError("already_granted", f"{stored} is already granted.")
        grant = {"kind": kind, "path": stored, "added_by": actor,
                 "added_at": now or datetime.now().isoformat(timespec="seconds")}
        grants.append(grant)
        _no_longer_former(entry, places)
        return grant

    places = _places_of(kind, stored)
    return update_entry(config, user, add)


def add_stores_in(config, user, folder, actor=None, limit=None):
    """Grant ``user`` every store directly inside ``folder`` (one ``store`` grant each); ``(added, skipped)``.

    For a curated folder of links: the grants name the links, which are
    followed to their targets, so a link leading outside the data directories
    is skipped (with its reason) rather than granted. Bounded by ``limit``
    (default ``dataset_folder_max_entries``) stores; all written in one change.
    """
    from datetime import datetime
    from .routes.dataset_folders import DEFAULT_MAX_ENTRIES, is_store_dir
    limit = int(limit or config.get("dataset_folder_max_entries") or DEFAULT_MAX_ENTRIES)
    _, root = normalise_grant(config, "dir", folder)
    candidates = []
    for name in sorted(os.listdir(root)):
        path = os.path.join(root, name)
        if name.startswith("."):
            continue
        if (name.endswith(".h5ad") and os.path.isfile(path)) or (os.path.isdir(path) and is_store_dir(path, name)):
            candidates.append(path)
    if len(candidates) > limit:
        raise GrantError("too_many", f"{folder} holds {len(candidates)} stores; at most {limit} can be granted at once.")
    wanted, skipped = [], []
    for path in candidates:
        try:
            wanted.append(normalise_grant(config, "store", path)[1])
        except GrantError as exc:
            skipped.append({"path": path, "reason": exc.reason})
    now = datetime.now().isoformat(timespec="seconds")

    def add(entry):
        grants = entry.setdefault("grants", [])
        if not isinstance(grants, list):
            raise ValueError("access.json: grants is not a list")
        have = {g.get("path") for g in grants if isinstance(g, dict)}
        added = []
        for path in wanted:
            if path in have:
                skipped.append({"path": path, "reason": "already_granted"})
                continue
            grants.append({"kind": "store", "path": path, "added_by": actor, "added_at": now})
            added.append(path)
        if not grants:
            entry.pop("grants")
        _no_longer_former(entry, set().union(*(places[path] for path in added)))
        return added

    places = {path: _places_of("store", path) for path in wanted}
    return update_entry(config, user, add), skipped


class Removed(list):
    """The grants that went; ``not_known`` are the stored paths of which could not be told whether they are the same folder. They stay."""
    not_known = ()


#: what is said where a grant went and such paths stay
MAY_BE_ANOTHER = ("Removed. A data folder does not answer: another grant in this list may be for the same folder. "
                  "Look at the list, or restrict or remove the user.")


def compare(follow, path, said):
    """Put into ``said``, for each path it names, whether that leads where ``path`` does by ``follow``; one whose place is not told stays as it is.

    What can be no path (a stored one with a zero byte) is another one: it raises nothing, for what was named may be gone already."""
    try:
        real = follow(path)
    except OSError:
        return None
    except ValueError:
        said.update(dict.fromkeys(said, False))
        return None
    for one in said:
        try:
            said[one] = follow(one) == real
        except OSError:
            pass
        except ValueError:
            said[one] = False
    return real


def remove_grant(config, user, path):
    """Revoke ``path`` (as stored, or any spelling of the same real path); the :class:`Removed` grants.

    What is stored as it was named goes at once. Other spellings need the disks, which are asked outside the file's lock; where one does not answer
    then, what was named is gone and another spelling stays in the list. Where each led is kept beside the grants (:func:`_keep_former`)."""
    removed = _remove(config, user, path)
    links = [grant["path"] for grant in removed if grant.get("kind") != "remote" and "\0" not in grant["path"]]
    if links:
        led = in_time(lambda: [canonical_spelling(link) for link in links], "spelling") or []
        if set(led) - set(links):           # the names were made of these
            try:
                update_entry(config, user, lambda entry: _keep_former(entry, led))
            except Exception:       # noqa: BLE001  (the grant is gone, and that is said)
                logger.exception("Where a removed grant led is not kept")
    return removed


def _remove(config, user, path):
    typed = os.path.abspath(os.path.expanduser(path))
    removed = Removed(_remove_stored(config, user, {path, typed, str(_prefix_or(path))}))
    stored = [g.get("path") for g in entry_of(user, config).get("grants") or [] if isinstance(g, dict) and g.get("kind") != "remote"]
    if not stored or is_remote_path(path):          # an address is no folder
        return removed

    said = {one: None for one in stored if isinstance(one, str)}

    def ask():
        """Whether each is the same folder; it stays None where that is not known."""
        compare(canonical_spelling, typed, said)
    in_time(ask, "spelling")
    known = dict(said)          # what is answered later changes nothing
    others, unknown = {one for one, same in known.items() if same}, [one for one, same in known.items() if same is None]
    if unknown and not removed and not others:
        raise GrantError("folder_silent", f"Whether the user has a grant for {path} is not known now: a data folder does not answer. Name it as it is listed.")
    if others:
        try:
            removed.extend(_remove_stored(config, user, others))
        except Exception:       # noqa: BLE001  (what was named is gone, and that is said)
            if not removed:
                raise
            logger.exception("Other spellings of a removed grant stay")
            unknown += sorted(others)
    removed.not_known = tuple(unknown)
    return removed


class _Out:
    """The one thread that may be out for a question to the data folders, and since when."""
    def __init__(self):
        self.lock, self.since = threading.Lock(), None


#: One for each question: a disk that does not answer keeps the thread that asked it, so there is never a second one
_out = {name: _Out() for name in ("folders", "table", "spelling", "roots", "stores", "places", "panel sets", "warnings")}


def in_time(ask, question="folders", seconds=None):
    """What ``ask`` gives, or None where a data folder's disk does not answer within ``seconds`` (:data:`ANSWER_S`); it is then asked on by itself.

    One thread is out for each ``question``. Who comes meanwhile waits for it no longer than those seconds from its beginning, so after them not at all;
    what it is answered is never theirs: they ask for themselves, or hear that it is not known. ``question`` may be an :class:`_Out` of the caller's own."""
    out = _out[question] if isinstance(question, str) else question
    since, seconds = out.since, ANSWER_S if seconds is None else seconds
    if not out.lock.acquire(timeout=seconds if since is None else max(0, seconds - (time.monotonic() - since))):
        return None
    out.since = time.monotonic()
    app, found = current_app._get_current_object() if has_app_context() else None, []

    def done():
        out.since = None
        out.lock.release()

    def work():
        try:
            with app.app_context() if app else contextlib.nullcontext():
                said = ask()
                found.append((None if app and disk_looks.waited_in_vain() else said, None))
        except Exception as exc:        # noqa: BLE001  (raised where it was asked)
            found.append((None, exc))
        finally:
            done()
    asks = threading.Thread(target=work, daemon=True, name="annzarro-folders")
    try:
        asks.start()
    except RuntimeError:        # no thread to be had: nobody would release it
        done()
        return None
    asks.join(seconds)
    if not found:
        return None
    said, failed = found[0]
    if failed is not None:
        raise failed
    return said


def _places_of(kind, stored):
    """``stored`` and where it leads: what :func:`remove_grant` keeps of that grant."""
    if kind == "remote":
        return set()
    with contextlib.suppress(OSError):
        return {stored, canonical_spelling(stored)}
    return {stored}


def _no_longer_former(entry, places):
    """A grant is given again: its names are its own as before."""
    former = [place for place in entry.get("former") or [] if place not in places]
    if former:
        entry["former"] = former
    else:
        entry.pop("former", None)


def _keep_former(entry, places):
    """Keep ``places``, where grants led that are taken away, in ``entry``: a link or an address with the name of a dataset there
    must not open one of another grant that would get that name (``path_display.anchors``)."""
    former = entry.get("former")
    former = former if isinstance(former, list) else []
    entry["former"] = former + [place for place in dict.fromkeys(places) if place not in former]


def _remove_stored(config, user, wanted):
    """The grants of ``user`` that are stored as one of ``wanted``, taken away."""
    def remove(entry):
        grants = entry.get("grants")
        if not isinstance(grants, list):
            return []
        kept, removed = [], []
        for grant in grants:
            stored = grant.get("path") if isinstance(grant, dict) else None
            (removed if isinstance(stored, str) and stored in wanted else kept).append(grant)
        if removed:
            if kept:
                entry["grants"] = kept
            else:
                entry.pop("grants", None)
            _keep_former(entry, [grant["path"] for grant in removed if grant.get("kind") != "remote"])
        return removed

    return update_entry(config, user, remove)


def _prefix_or(path):
    try:
        return _Prefix.parse(path) if is_remote_path(path) else ""
    except ValueError:
        return ""


def set_restricted(config, user, restricted):
    """Turn the restriction of ``user`` on or off (the grants stay); the previous value."""
    def change(entry):
        before = _flag(entry) if entry else False
        if restricted:
            entry["restricted"] = True
        else:
            entry.pop("restricted", None)
        return before

    return update_entry(config, user, change)


def describe(user, config=None):
    """What an admin sees of ``user``'s access: ``{restricted, grants: [...]}`` with each grant's state."""
    entry = entry_of(user, config)
    grants = grants_of(user, config)
    return {"restricted": is_restricted(user, config),
            "grants": [{"kind": g["kind"], "path": g["path"], "real": g["real"] if g["kind"] != "remote" else None,
                        "active": g["active"], "inactive_reason": g["reason"],
                        "added_by": g.get("added_by"), "added_at": g.get("added_at")} for g in grants.all],
            "policy": entry.get("policy") or {}}


def unavailable_reply():
    """The 503 for a logged-in non-admin while ``access.json`` cannot be trusted; None otherwise.

    Admins are not held up, so they can repair the file. With login off there
    are no users, so no restriction.
    """
    user, is_admin = permissions.current_user()
    if not user or is_admin:
        return None
    error = store_error()
    if error is None:
        return None
    _log_unavailable(error)
    return jsonify({"error": "Dataset access is unavailable right now. Ask an administrator.",
                    "reason": "access_unavailable",
                    "code": "store_unreadable"}), 503


_unavailable_logged = [0.0]


def _log_unavailable(error):
    now = time.monotonic()
    if now - _unavailable_logged[0] >= LOG_WINDOW_S:
        _unavailable_logged[0] = now
        logger.error(f"access.json cannot be read ({error}): every non-admin is refused with 503 "
                     f"access_unavailable until an administrator repairs or removes it")


def entry_path(entry):
    """The path of a listing entry (a dict with ``path``), None for anything else."""
    return entry.get("path") if isinstance(entry, dict) else None


def filter_entries(entries, key=entry_path):
    """``entries`` of a listing the requester may see.

    Identity for admins, anonymous requests and unrestricted users, which is
    one lookup. For a restricted user, entries whose ``key`` they may not read
    are dropped.
    """
    user, is_admin = permissions.current_user()
    if user is None or is_admin or not is_restricted(user):
        return entries
    # an entry that names no path cannot be shown to a restricted user
    return [entry for entry in entries if key(entry) and _readable(user, key(entry))]


def missing_store(path):
    """Whether ``path`` names a local store that is not there (a remote URL never does)."""
    return bool(path) and not is_remote_path(path) and not os.path.exists(path)


def remember_spelling(resolved, original):
    """Note how the client spelled a path the server resolved against ``data_dir``."""
    if resolved != original:
        if "requested_paths" not in g:
            g.requested_paths = {}
        g.requested_paths[resolved] = original


def spelled(path):
    """``path`` as the client wrote it (itself when it was not resolved)."""
    return g.get("requested_paths", {}).get(path, path)


def restricted_user():
    """The name of the current requester when they are a logged-in non-admin who is restricted, else None."""
    user, is_admin = permissions.current_user()
    return user if user and not is_admin and is_restricted(user) else None


def is_restricted_requester():
    """Whether the current requester is a logged-in non-admin who is restricted."""
    return restricted_user() is not None


def refusal(value):
    """The reply for a path of the current request that the requester may not open."""
    segment = (request.view_args or {}).get("dataset_path")
    return not_found(value, segment=bool(segment) and value == segment, endpoint=request.endpoint)


def not_found(path=None, segment=False, endpoint=None):
    """The reply a nonexistent store gets (404 ``not_found``).

    ``segment`` is the ``/datasets/<path>`` form, which names the path in the
    URL instead of an argument. A listing answers as it does for a folder
    that does not exist.
    """
    if endpoint == "list_legacy_datasets":
        return jsonify({"datasets": []})
    path = spelled(path) if path is not None else None
    if endpoint == "list_directory":
        return jsonify({"error": f"Directory not found: {spelled(request.args.get('path'))}", "reason": "not_found"}), 404
    if endpoint in FOLDER_ENDPOINTS:
        return jsonify({"error": "Folder not found", "reason": "not_found"}), 404
    if segment:
        return jsonify({"error": "Dataset not found. The dataset in this address is relative "
                                 "to the server's data directory.",
                        "reason": "not_found"}), 404
    return jsonify({"error": f"Dataset not found: {path}" if path is not None else "Not found",
                    "exception": "FileNotFoundError",
                    "reason": "not_found"}), 404


def not_now():
    """The reply for a path of the requester's own of which nothing is known just now."""
    return jsonify({"error": "This cannot be checked just now. Try again; if it stays so, tell your administrator.", "reason": "busy"}), 503, {"Retry-After": "2"}


def list_not_known(listed):
    """:func:`not_now` in place of an empty list of a restricted user, where a place on a disk was given to them that cannot be told now; else None."""
    user = None if listed else restricted_user()
    grants = grants_of(user) if user else None
    if grants and not grants.settled and any(one["kind"] != "remote" and not one["active"] for one in grants.all):
        return not_now()
    return None


def _readable(user, value):
    """``may_read`` for a path or URL as the request spells it (a blank one names nothing)."""
    return True if not value else may_read(user, value)


def _named(endpoint):
    """``[(spelling, is_segment)]``: every path or URL the request names that the gate checks."""
    segment = (request.view_args or {}).get("dataset_path")
    named = [(value, bool(segment) and value == segment) for value in confinement.request_paths(remote=True)]
    extra = URL_ENDPOINTS.get(endpoint)
    if extra and request.args.get(extra):
        named.append((request.args.get(extra), False))
    folder = FOLDER_ENDPOINTS.get(endpoint)
    if folder and request.args.get(folder):
        from .routes import dataset_folders
        named.append((dataset_folders._resolve_folder(current_app.config, request.args.get(folder)), False))
    return named


def enforce():
    """``before_request`` hook: undeclared endpoints and unreadable paths answer 404."""
    endpoint = request.endpoint
    if endpoint is None:
        return None   # no route matched: Flask answers 404/405 itself
    kind = gate_of(current_app, endpoint)
    if kind is None:
        logger.error(f"Endpoint {endpoint!r} ({request.path}) declares no access gate; refused for everyone. "
                     f"Add @access.gate(...) under its @app.route.")
        return not_found()
    if kind in DATA_KINDS:
        unavailable = unavailable_reply()
        if unavailable is not None:
            return unavailable
    if kind == "admin" and not getattr(current_app.view_functions.get(endpoint), "_annzarro_admin", False):
        # `status` and `cache/info` do not check the role themselves (the admin interface's slice 4
        # will); they name the data directory and every dataset in the cache, which a restricted
        # user is never told. The routes that guard themselves answer for themselves.
        if is_restricted_requester():
            return jsonify({"error": "Only an admin can do that.", "reason": "admin_only"}), 403
        return None
    if kind not in PATH_KINDS:
        return None
    if not is_restricted_requester():
        return None
    user = permissions.current_user()[0]
    for value, segment in _named(endpoint):
        if not _readable(user, value) or value in g.get("unclear_names", ()) or value in g.get("names_not_known", ()):
            _log_refusal(user, spelled(value))
            # below a grant of theirs, as it is written; or a name of theirs whose dataset is not told (path_display.py)
            # (names_not_known holds only what no counting grant covers: every value in it is refused here, a readable one too)
            if value in g.get("names_not_known", ()) or value in g.get("_access_not_known", ()) and value not in g.get("unclear_names", ()) \
                    and grants_of(user).names(value):
                return not_now()
            return not_found(value, segment=segment, endpoint=endpoint)
    return None


#: At most this many refusals per requester per window reach the log; the rest are counted.
LOG_BURST = 10
LOG_WINDOW_S = 60
_refusals = {}   # user: [window start, logged, suppressed]
_refusals_lock = threading.Lock()


_unfollowed_logged = {}     # path: when


def _log_unfollowed(path, exc):
    """Name a path that could not be followed and why, once a minute for each."""
    now = time.monotonic()
    with _refusals_lock:
        if now - _unfollowed_logged.get(path, -LOG_WINDOW_S) < LOG_WINDOW_S:
            return
        if len(_unfollowed_logged) >= 1000:
            _unfollowed_logged.clear()
        _unfollowed_logged[path] = now
    logger.warning("The place of %s cannot be told (%s): restricted users do not read it by that look", path, exc)


def _log_refusal(user, value):
    """Log a refusal at INFO, but not more than ``LOG_BURST`` a minute per user, then one summary."""
    now = time.monotonic()
    with _refusals_lock:
        state = _refusals.get(user)
        if state is None or now - state[0] >= LOG_WINDOW_S:
            if state and state[2]:
                logger.info(f"{state[2]} further refusals for {user!r} were not logged in the last minute")
            state = _refusals[user] = [now, 0, 0]
        if state[1] < LOG_BURST:
            state[1] += 1
            logger.info(f"Refused {user!r} {request.path}: {value!r} is not in their grants")
            return
        state[2] += 1
        if state[2] == 1:
            logger.info(f"More than {LOG_BURST} refusals a minute for {user!r}: the rest are counted, "
                        f"and summarised when the minute ends")


def mark_vary(response):
    """``after_request`` hook: replies that depend on the requester say so."""
    kind = gate_of(current_app, request.endpoint) if request.endpoint else None
    if kind in DATA_KINDS:
        response.vary.add("Cookie")
    return response


def install(app):
    """Register the gate's hooks (call right after ``confinement.enforce``)."""
    declare(app, "static", "public")
    app.before_request(enforce)
    app.after_request(mark_vary)
