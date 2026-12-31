"""Whether the owners of share links still may have them: a right that was lost puts the link on hold, and none opens by itself when it is back.

A right stands in three files (the users, ``access.json``, ``overlay.json``) and in the configuration. :func:`guarded` goes around each write of ours,
:func:`look` runs at every start and before each request that finds one of the files changed. Both ask one question of each link that is not ended
(:func:`_lost`) and write down the answer (:mod:`share_links`). What cannot be read says nothing: the link opens for nobody then, but is not put on hold."""
from __future__ import annotations

import contextlib
import json
import logging
import os
import shutil
import tempfile
from time import monotonic

from annzarro.server import atomic_store, confinement, share_links

RIGHT_LOST, TURNED_OFF, NEW_PASSWORD, ACCOUNT_GONE = "right_lost", "turned_off", "new_password", "account_gone"

_logger = logging.getLogger(__name__)
#: chosen: seconds until the question is asked again of the same files where something could not be told or written
AGAIN_S = 5
_asked: dict = {}           # links file: (the stamps of the three files when this process asked last, when to ask again or None)


class HoldOwed(atomic_store.LockTimeout):
    """A right is given back while a link that lost it could not be put on hold."""

    public = "The share links could not be put on hold, so nothing was changed. Free some disk space, then try again."


class AskFirst(Exception):
    """``data`` gives a data folder, and the links were not asked of the files as they are: :func:`asked_first`, with none of them held."""

    def __init__(self, data):
        super().__init__("the share links are asked before a data folder is given")
        self.data = json.loads(json.dumps(data))


class _Unknown(Exception):
    """Something the answer hangs on cannot be read now."""


def _files(config) -> list:
    from .admin import overlay, settings
    from .auth import resolve_user_file
    return [os.path.abspath(resolve_user_file(config.get("user_file") or "users.json")), settings.access_path(config), overlay.path(config)]


def _stamps(config) -> list:
    return [atomic_store.stamp(path) for path in _files(config)]


# -- the question ----------------------------------------------------------------------------

@contextlib.contextmanager
def _asking(config):
    """An application that knows the settings and the three files as they are now and nothing a request remembers; the command line has no other."""
    from flask import Flask
    from .admin import settings
    from .auth import AuthManager
    from .policy.registry import REGISTRY, load_declarations
    from .policy.resolver import PolicyEngine
    from .policy.routes import EXTENSION
    load_declarations()
    app = Flask("annzarro")
    app.config.update(config)
    app.auth_manager = app.config["AUTH_MANAGER"] = AuthManager(user_file=_files(config)[0])
    if not app.auth_manager.is_current():
        raise _Unknown("the users file")
    app.extensions[EXTENSION] = PolicyEngine(app.config, REGISTRY)
    settings.wire_sources(app)
    with app.app_context():
        yield app.config


def _has_folder(config, path) -> bool:
    from .admin import overlay
    if confinement.is_inside(path, confinement.configured_roots(config)):
        return True
    away = False
    for root in overlay.resolve_roots(config):
        if confinement.is_inside(path, [root["real"]] if root.get("real") else []):
            if root["active"]:
                return True
            away = away or root.get("inactive_reason") == "missing"
    if away:
        raise _Unknown(path)
    return False


def _lost(config, link, folders):
    """None while the owner of ``link`` may have it, else ``(state, why)``; the data folders are looked at only for ``folders``."""
    from . import share_policy
    from .agent.tokens import account_of
    held = account_of(config, "user:" + link["owner"])
    if held is None or held[0] != link["account"][0]:
        return share_links.ENDED, ACCOUNT_GONE
    if held != link["account"]:
        return share_links.ENDED, NEW_PASSWORD
    if share_policy.mode_now() == "off":
        return share_links.WAITS, TURNED_OFF
    share_policy.ticked_now(link["owner"])
    if not share_links.may_share(config, link["owner"]) or folders and not _has_folder(config, link["path"]):
        return share_links.WAITS, RIGHT_LOST
    return None


def _answers(config, links, folders=True) -> dict:
    """``{id: None or (state, why)}``; a link of which nothing can be said is not in it."""
    if not links:
        return {}
    if not config.get("auth_enabled", False):
        return dict.fromkeys(links, (share_links.WAITS, TURNED_OFF))
    found = {}
    try:
        with _asking(config) as now:
            from . import access
            from .admin import overlay
            if access.store_error(now) is not None or not overlay.status(now)["ok"]:
                return {}
            for lid, link in links.items():
                with contextlib.suppress(_Unknown):
                    found[lid] = _lost(now, link, folders)
    except Exception as exc:        # noqa: BLE001  (whatever cannot be read: nothing is said)
        _logger.warning("Whether the owners of share links still may have them cannot be told now (%s)", exc)
    return found


# -- what is written down --------------------------------------------------------------------

def _not_ended(config) -> dict:
    now = share_links.clock()
    return {lid: link for lid, link in share_links.read(config).items() if link["state"] != share_links.ENDED and now < link["ends"]}


def _ask(config, folders=True) -> dict:
    """Ask of every link and write down what was lost; the answers."""
    links = _not_ended(config)
    found = _answers(config, links, folders)
    share_links.put(config, {lid: said for lid, said in found.items() if said and (said[0] == share_links.ENDED or links[lid]["state"] == "open")})
    return found


def look(config, always=False) -> None:
    """Ask again where one of the files is not the one this process asked last, or ``always`` (a start: the configuration may be another).
    Raises where a hold cannot be written; that, and what could not be told, is asked again a little later."""
    if not _not_ended(config):
        return
    key = share_links._path(config)
    now = _stamps(config)
    stamps, again = _asked.get(key, (None, None))
    if not always and stamps == now and (again is None or monotonic() < again):
        return
    _asked[key] = now, monotonic() + AGAIN_S
    links = _not_ended(config)
    if len(_ask(config)) == len(links):
        _asked[key] = now, None


def _would_have(config, path, data, owed, folders) -> bool:
    """Whether a link of ``owed`` would have its right again with ``data`` in the file ``path``. Asked of copies: others read the file itself."""
    with tempfile.TemporaryDirectory(prefix="annzarro-rights-") as folder:
        trial = {**config, "user_file": os.path.join(folder, "users.json")}
        for theirs, copy in zip(_files(config), _files(trial)):
            os.makedirs(os.path.dirname(copy), exist_ok=True)
            if os.path.realpath(theirs) == os.path.realpath(path):
                with open(copy, "w", encoding="utf-8") as handle:
                    json.dump(data, handle)
            elif os.path.exists(theirs):
                shutil.copyfile(theirs, copy)
        found = _answers(trial, owed, folders)
    return any(found.get(lid) is None for lid in owed)          # yes, or nobody can tell


def _whole(config):
    manager = config.get("AUTH_MANAGER")
    if manager is not None and manager.agent_config:
        return {**manager.agent_config, "user_file": config.get("user_file")}         # the command line hands on a part of it
    return config


def _moves_folders(config, path, data):
    """What ``data`` does to the list of data folders: None, ``"takes"`` where it only takes some off, else ``"gives"``, also where that cannot be told."""
    if os.path.abspath(path) in [os.path.abspath(one) for one in _files(config)[:2]]:        # the users, and access.json
        return None
    try:
        before, after = (said.get("data_roots") or [] for said in (atomic_store.read_json(path, {}), data))
        return None if before == after else "takes" if all(root in before for root in after) else "gives"
    except Exception:           # noqa: BLE001
        return "gives"


def _refused(config, path, data, folders) -> bool:
    """Writes down the holds that are owed; whether that failed and ``data`` gives one of those links its right back."""
    try:
        _ask(config, folders)
        return False
    except Exception as exc:        # noqa: BLE001  (a full disk, a busy lock)
        _logger.error("Share links whose owners lost the right could not be put on hold: %s", exc)
        links = _not_ended(config)
        owed = {lid: links[lid] for lid, said in _answers(config, links, folders).items() if said and links[lid]["state"] == "open"}
        try:
            return bool(owed) and _would_have(config, path, data, owed, folders)
        except OSError:
            return True


def asked_first(config, path, data):
    """What :func:`guarded` needs to know of the data folders before ``data`` gives one, asked while none of the files is held."""
    config = _whole(config)
    stamps = _stamps(config)
    return stamps, data, _refused(config, path, data, True)


def folders_changed(config) -> None:
    """After a data folder was added or taken off, with none of the files held: what the links lost is written down, or by the next look."""
    config = _whole(config)
    if config.get("auth_enabled", False):
        try:
            look(config)
        except Exception:       # noqa: BLE001
            _logger.exception("Share links whose owners lost the right could not be put on hold; the next look tries again")


@contextlib.contextmanager
def guarded(config, path, data, asked=None):
    """Around the write of ``data`` to ``path``, one of the three files, under its lock, **which is held for no look at a data folder**. A hold that is
    still owed is written before it; where that cannot be, a change that gives the right back is refused, and no other. What the change takes is held
    after it, or by the next look. A data folder is given only with what :func:`asked_first` said of the files as they still are, else :class:`AskFirst`."""
    config = _whole(config)
    if not config.get("auth_enabled", False) or not _not_ended(config):
        yield
        return
    moves = _moves_folders(config, path, data)
    if moves == "gives" and (asked is None or asked[:2] != (_stamps(config), data)):
        raise AskFirst(data)
    if asked[2] if moves == "gives" else _refused(config, path, data, False):
        raise HoldOwed(HoldOwed.public)
    yield
    if moves is not None:           # :func:`folders_changed`, once the file is free
        return
    try:
        _ask(config, False)
    except Exception:       # noqa: BLE001
        _logger.exception("Share links whose owners lost the right could not be put on hold; the next look tries again")
