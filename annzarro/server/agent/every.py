"""The rule "every dataset I can open here, now and later": a mark on a grant with its end, never a list (``grant["every"]``).

What it reaches is what the page's own search finds (``store_walk``). A walk is kept for ``KEPT_S`` seconds and says only WHICH datasets there are and
what they are called; everything else is asked at the call: the rule, the way to the dataset, the user's right, and whether the user took it away.
An agent's text is looked up in the walk before any file is touched. A dataset is called by its whole path below the folder the walk began at, so a name
does not come to mean another dataset; where two such folders give the same first part, nothing below either is reached.
"""
from __future__ import annotations

import os
import threading
import time
from typing import NamedTuple, Optional

from flask import current_app

from annzarro.server import access, confinement, store_walk
from annzarro.server.policy import agents as settings

from . import outside
from . import outside

DAYS = 7
KEPT_S = 60.0           # chosen: how old the answer to "which datasets are there" may be
WAIT_S = 20.0           # chosen: the longest a call waits for a walk; then the agent is told to ask again
READ_NAMED = 50         # chosen: datasets used under the rule whose first use the Activity names
READ_SHOWN = 5          # chosen: those the agent's row names; the others are asked for (:func:`lists`)
READ_AGAIN_S = 60       # chosen: how often the last use of one dataset is written down
PAGE = 100              # chosen: names in one answer to an agent
MAX_OUT = 500           # chosen: datasets taken away; one more ends the rule
IMAGES = "ask"          # what the one choice of Images begins at

clock = time.monotonic


class Busy(Exception):
    """The walk has not ended yet."""


class Start(NamedTuple):
    """A folder (or a granted dataset) a walk begins at."""
    path: str
    prefix: str         # what stands before the path below it in a name; "" for the data folder


class Place(NamedTuple):
    path: str
    real: str
    start: Start


class Found(NamedTuple):
    datasets: dict      # name: Place, in the order of the names
    complete: bool      # False: the walk stopped at a limit
    left_out: bool      # some are left out: two folders share a name, or an added folder lies at the top of the file system
    at: float


def offered(config, user) -> bool:
    """Whether the user of the key ``user`` may choose the rule here."""
    return not user.startswith("visitor:") and bool(settings.setting(config, "agent.every_dataset"))


def new(now, before=None) -> dict:
    """The rule as it is set or renewed at ``now``. What the user took away before stays out; their choice of Images stays only where the rule still holds."""
    holds = bool(before and before.get("until") and before["from"] <= now < before["until"])
    return {**(before or none()), "from": now, "until": now + DAYS * 86400, "images": images({"every": before}) if holds else IMAGES, **_apart(before)}


def images(grant) -> str:
    """The one choice of Images for all datasets under the rule; what is no known word asks."""
    from . import grants
    chosen = (grant.get("every") or {}).get("images")
    return chosen if chosen in grants.IMAGE_SCOPES else IMAGES


def none(before=None) -> dict:
    """The mark without the rule: it holds only what the user keeps out, for when they set the rule. ``in_force`` alone says whether the rule holds."""
    return {"from": None, "until": None, "out": list((before or {}).get("out") or ()), "read": {}, **_apart(before)}


def _apart(before) -> dict:
    """That the user chose Images for all themselves outlives the rule, also an Off from before that was written down."""
    return {"apart": True} if before and (before.get("apart") or images({"every": before}) == "off") else {}


def keep_out(rule, known, called) -> None:
    """``known``: :func:`identity` of a dataset taken away; ``called``: how the page named it. Where there is no room for one more, the rule ends."""
    for path in (called, known["path"]):
        rule["read"].pop(path, None)
    if known in rule["out"]:
        return
    if len(rule["out"]) >= MAX_OUT:
        rule["until"] = None
    else:
        rule["out"].append(known)


def let_in(rule, known) -> None:
    """The user gave the dataset by name: their later word."""
    rule["out"] = [row for row in rule["out"] if row["path"] != known["path"] and (not known["number"] or row["number"] != known["number"])]


def shown(config, grant, now) -> Optional[dict]:
    """The mark as the page has it, or None: ``until`` (None: the rule does not hold), ``begun`` (it was set and not switched off), how many datasets the
    user keeps out, how many the agent has used under it, and the last of them, the last used first; ``images``: the one choice for all of them, ``apart``: there where the
    user made it themselves."""
    from . import grants
    rule = grant.get("every")
    if not rule:
        return None
    used = _used(grant)
    return {"until": grants.iso(min(rule["until"], grant["expires_ts"])) if config is not None and in_force(config, grant, now) else None, "begun": rule["from"] is not None,
            "out": len(rule["out"]), "used": len(used), "read": used[:READ_SHOWN], "images": images(grant), **({"apart": True} if rule.get("apart") else {})}


def _used(grant) -> list:
    read = grant["every"]["read"]
    return sorted((path for path in read if path not in grant["datasets"]), key=lambda path: -read[path])


def lately(grant) -> list:
    """Those that the agent's row names."""
    return _used(grant)[:READ_SHOWN] if grant.get("every") else []


def called_so(grant) -> dict:
    """``{dataset: the name the agent used}`` of :func:`lately`."""
    those = lately(grant)
    return {path: name for name, path in (grant.get("once_called") or {}).items() if path in those}


def lists(grant) -> dict:
    """All that :func:`shown` only counts, by path."""
    rule = grant.get("every") or none()
    return {"used": _used(grant) if grant.get("every") else [], "out": [row["path"] for row in rule["out"]]}


def in_force(config, grant, now) -> bool:
    """``now`` before the rule's start counts as its end: the clock was set back."""
    rule = grant.get("every")
    return bool(rule and rule.get("until") and grant.get("key") and rule["from"] <= now < rule["until"] and offered(config, grant["user"]))


@outside.looks
def _added(config) -> tuple:
    """The added folders a walk begins at."""
    from annzarro.server.admin import overlay
    from . import datasets
    return tuple(root["path"] for root in overlay.resolve_roots(config)
                 if root["active"] and not datasets._top(os.path.realpath(root["path"])))       # there a name would be the server's own path


@outside.looks(user=True)
def _leads(config, user_name, start, path, restricted) -> bool:
    return store_walk.still_leads(config, start, path, restricted)


def _starts(config, user_name) -> list:
    from . import datasets
    if datasets.restricted(user_name):
        return [Start(grant["real"], grant["name"]) for grant in access.grants_of(user_name).active()]
    return [Start(datasets._data_dir(config), ""), *(Start(path, os.path.basename(path.rstrip(os.sep))) for path in _added(config))]


def told_from(config, user_name, grant) -> None:
    """Keep the folders whose datasets the agent is about to be told of under the rule (``grant["every_from"]``), for :func:`another`. They stay
    with the grant when the rule ends or a folder is taken back."""
    from . import store
    kept = grant.get("every_from") or []
    new = [[start.prefix, start.path] for start in _starts(config, user_name) if [start.prefix, start.path] not in kept]
    if new:
        def add(data):
            if grant["id"] in data["grants"]:
                row = data["grants"][grant["id"]].setdefault("every_from", [])
                row += [one for one in new if one not in row]
        store.update(config, add)
        grant["every_from"] = [*kept, *new]


def another(grant, name, real) -> bool:
    """Whether ``name`` is what the rule's list calls, or called, a dataset other than the one at ``real``. Looked up where the name leads from each folder
    the agent was told of, so no list of names is kept; a dataset that is not there any more is not known."""
    for prefix, folder in grant.get("every_from") or ():
        if prefix and name != prefix and not name.startswith(prefix + "/"):
            continue
        below = name[len(prefix):].strip("/") if prefix else name
        path = os.path.join(folder, *below.split("/")) if below else folder
        if outside.lexists(path) and outside.realpath(path) != real:
            return True
    return False


def _free(config, grant, held, name, dataset) -> bool:
    """Whether the rule may give ``dataset`` by ``name``: the agent was not told that name of another one."""
    from . import datasets
    return datasets.free(config, held, name, dataset.path) and not another(grant, name, dataset.real)


def _heads(start) -> set:
    """The first parts of the names of what lies below ``start``. Case is set aside."""
    if start.prefix:
        return {start.prefix.casefold()}
    try:
        return {name.casefold() for name in os.listdir(start.path)}
    except OSError:
        return set()


def _shaped_by(config, user_name) -> tuple:
    """All that shapes a walk. Accounts without restrictions share one."""
    from . import datasets
    return (user_name if datasets.restricted(user_name) else None, tuple(_starts(config, user_name)),
            tuple(confinement.allowed_roots(config)), config.get("dataset_search_max_depth"), config.get("dataset_search_max_entries"))


def _look(config, user_name) -> Found:
    from annzarro.server.routes import dataset_folders as df
    from . import datasets
    stats, starts = store_walk.WalkStats(), _starts(config, user_name)
    taken, twice = set(), set()
    for start in starts:
        heads = _heads(start)
        twice |= heads & taken
        taken |= heads
    out, seen, left_out = {}, set(), False
    for entry in store_walk.iter_stores(config, None, user_name if datasets.restricted(user_name) else None, None,
                                        int(config.get("dataset_search_max_depth") or df.DEFAULT_SEARCH_DEPTH),
                                        int(config.get("dataset_search_max_entries") or df.DEFAULT_SEARCH_VISITED), stats):
        path = os.path.abspath(entry["path"])           # the data folder can be given as a relative path
        start = next((s for s in starts if path == s.path or datasets._below(path, s.path)), None)
        real = os.path.realpath(path)
        if start is None:
            left_out = True
            continue
        if real in seen:
            continue
        below = "" if path == start.path else os.path.relpath(path, start.path).replace(os.sep, "/")
        name = "/".join(part for part in (start.prefix, below) if part)
        if name.split("/")[0].casefold() in twice:
            left_out = True
            continue
        seen.add(real)
        out[name] = Place(path, real, start)
    return Found(dict(sorted(out.items())), not stats.truncated, left_out, clock())


class _Walk:
    def __init__(self):
        self.done, self.found = threading.Event(), None


_kept, _running, _lock = {}, {}, threading.Lock()


def found(config, user_name) -> Found:
    """Which datasets the user's walk finds, at most ``KEPT_S`` old. One walk at a time for each view; raises :class:`Busy` after ``WAIT_S``."""
    key = _shaped_by(config, user_name)
    with _lock:
        for old in [k for k, held in _kept.items() if clock() - held.at >= KEPT_S]:
            del _kept[old]
        if key in _kept:
            return _kept[key]
        walk, mine = _running.get(key), False
        if walk is None:
            walk, mine = _running.setdefault(key, _Walk()), True
    if mine:
        app = current_app._get_current_object()

        def run():
            try:
                with app.test_request_context("/"):         # the walk reads the requester; nobody asks here
                    walk.found = _look(config, user_name)
            finally:
                with _lock:
                    _running.pop(key, None)
                    if walk.found is not None:
                        _kept[key] = walk.found
                walk.done.set()
        try:
            threading.Thread(target=run, daemon=True, name="agent-datasets").start()
        except RuntimeError:          # no thread to be had: the next call begins anew
            with _lock:
                _running.pop(key, None)
            walk.done.set()
    if not walk.done.wait(WAIT_S) or walk.found is None:
        raise Busy()
    return walk.found


def was_read(config, user, grant, dataset, name, address=None) -> None:
    """Note that an agent uses ``dataset`` under the rule, by ``name``, which stays that dataset's; for the panel, and the first time for the Activity, which names ``READ_NAMED`` of them. Every
    use has its own record beside this one."""
    from . import activity, grants, store
    rule = grant.get("every")
    now = grants.clock()
    if dataset in grant["datasets"] or not in_force(config, grant, now) or now - rule["read"].get(dataset, 0) < READ_AGAIN_S:
        return

    def run(data):
        row = data["grants"].get(grant["id"]) or {}
        kept = row.get("every")
        if not kept or kept["from"] is None:
            return False
        read, first = kept["read"], dataset not in kept["read"]
        read[dataset] = now
        row.setdefault("once_called", {}).setdefault(name, dataset)
        if len(read) > MAX_OUT:
            del read[min(read, key=read.get)]
        return first and len(read) <= READ_NAMED
    if store.update(config, run):
        activity.record(config, user=user, **activity.about(config, user, '"{agent}" used {dataset} for the first time. It may read every dataset you can open.',
                                                            dataset, agent=grant["name"]),
                        action="agent.every_first", grant=grant["id"], agent=grant["name"], via="agent", address=address)


@outside.looks(config=False)
def _number(path) -> tuple:
    """``(file number, device)``; a file system without file numbers gives 0, which is nobody's."""
    try:
        there = os.stat(path)
        return there.st_ino, there.st_dev
    except OSError:
        return 0, None


def _root_of(config, real) -> Optional[str]:
    """The data folder or added folder on whose device ``real`` lies: the one that holds it, else any on that device."""
    from . import datasets
    device = _number(real)[1]
    roots = [root for root in confinement.allowed_roots(config) if device is not None and _number(root)[1] == device]
    return next((root for root in roots if datasets._below(real, root)), roots[0] if roots else None)


@outside.looks
def identity(config, real) -> dict:
    """What a dataset taken away is known by. The device's number is not kept: it may change with every mount and on every computer."""
    return {"path": real, "number": _number(real)[0], "root": _root_of(config, real)}


def _is_out(config, out, real) -> bool:
    from . import datasets
    if not out:
        return False
    paths = {row["path"] for row in out}
    numbers = {}
    for row in out:
        if row.get("number"):
            numbers.setdefault(row["number"], []).append(row.get("root"))
    at = real
    while True:                                     # the dataset, and each folder that holds it
        if at in paths:
            return True
        number, device = _number(at)
        if number and any(root is None or _number(root)[1] in (device, None) for root in numbers.get(number, ())):
            return True
        above = os.path.dirname(at)
        if above == at:
            return False
        at = above


def _open_now(config, user_name, grant, dataset) -> bool:
    """Everything but the walk, asked now."""
    from . import datasets
    if dataset.start not in _starts(config, user_name):
        return False
    restricted = user_name if datasets.restricted(user_name) else None
    if dataset.path != dataset.start.path and not _leads(config, user_name, dataset.start.path, dataset.path, restricted):
        return False
    if outside.realpath(dataset.path) != dataset.real or datasets.resolve(config, user_name, dataset.path) != dataset.real:
        return False
    return not _is_out(config, grant["every"].get("out"), dataset.real)


def called(config, user_name, grant, text, now) -> Optional[str]:
    """The path of the dataset an agent calls ``text``, where the rule gives it that dataset now; else None. No file is touched for a text that is no name."""
    if not in_force(config, grant, now):
        return None
    from . import datasets
    dataset = found(config, user_name).datasets.get(text)
    return dataset.path if dataset is not None and _free(config, grant, datasets.holders(config, user_name, grant), text, dataset) and _open_now(config, user_name, grant, dataset) else None


def holds(config, user_name, grant, path, now) -> bool:
    """Whether the rule gives the dataset at ``path`` now. Only for a path of AnnZarro's own: one it kept from :func:`called`, or that of a dataset the
    user's page has open. No walk is made for it."""
    from . import datasets
    if not in_force(config, grant, now) or not isinstance(path, str) or not os.path.isabs(path):
        return False
    start = next((s for s in _starts(config, user_name) if path == s.path or datasets._below(path, s.path)), None)
    return start is not None and _open_now(config, user_name, grant, Place(path, outside.realpath(path), start))


def page_of(config, user_name, grant, after, most, without=()) -> dict:
    """The names after ``after``, at most ``most``: ``{"names", "more", "complete"}``. The right is asked of each. ``without``: real paths."""
    from . import datasets
    seen, held, names, more = found(config, user_name), datasets.holders(config, user_name, grant), [], False
    for name, dataset in seen.datasets.items():
        if name <= (after or "") or dataset.real in without or not _free(config, grant, held, name, dataset) or not _open_now(config, user_name, grant, dataset):
            continue
        if len(names) == most:
            more = True
            break
        names.append(name)
    return {"names": names, "more": more, "complete": seen.complete}
