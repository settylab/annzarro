"""Share links: ONE dataset for somebody without an account, for a time.

A signed-in user who may share makes a link; whoever opens it is a **guest**: a requester of its own, ``guest:<link>`` (no account can have a
colon), which :func:`permissions.current_user` names and :mod:`access` always restricts, to that one dataset. What a guest may ask for at all is the
mark ``gate(kind, guest=True)`` on a route; every other route answers as one that is not there.

``<state_dir>/share-links.json`` holds the links. Nothing in it opens one: of the token and of a browser's cookie only a hash is kept. Each request reads
the file as it is now, so an end holds in every worker at once, and asks again whether the owner may still share and may still open the dataset."""
from __future__ import annotations

import contextlib
import copy
import hashlib
import hmac
import os
import re
import secrets
import time

from flask import current_app, has_request_context, request

from annzarro.server import atomic_store, transport

FILE = "share-links.json"
EMPTY = {"version": 1, "links": {}}
PREFIX = "guest:"
COOKIE = "annzarro_guest_"
DAY_S = 86400
#: chosen: the days a link lasts when nothing is said, and at most
DAYS, MAX_DAYS = 7, 30
#: chosen: the links one user can have open, and the browsers one link remembers (one that is for the first browser only has one)
MAX_LINKS, MAX_BROWSERS = 50, 100
#: chosen: of the links that are over, each owner's list keeps so many, for so long
KEEP_OVER, KEEP_OVER_S = 50, 30 * DAY_S
#: chosen: seconds between two writes of a browser's last use
TOUCH_S = 60
#: chosen: seconds between two times that a link has its dataset read anew because another file number stands there
ANEW_S = 60
#: Why a link does not open now, beside its end: ``waits`` until its owner says go on.
WAITS, ENDED = "waits", "ended"
_TOKEN = re.compile(r"^[A-Za-z0-9_-]{43}$")

clock = time.time


class ShareError(ValueError):
    """A link that is not made or not opened; ``code`` is the reason."""

    def __init__(self, code):
        super().__init__(code)
        self.code = code


def _digest(secret) -> str:
    return hashlib.sha256(secret.encode("ascii")).hexdigest()


def _path(config) -> str:
    from .agent.instance import state_dir
    return str(state_dir(config) / FILE)


def read(config) -> dict:
    """The links as they are now (read-only). A file that cannot be read holds none: guests are refused."""
    from .agent.files import cached
    try:
        links = cached(_path(config), EMPTY).get().get("links")
    except (OSError, ValueError, AttributeError):
        return {}
    return links if isinstance(links, dict) else {}


def _update(config, mutate):
    from annzarro.utils import private_files
    directory = os.path.dirname(_path(config))
    if not os.path.isdir(directory):
        private_files.makedirs(directory)
    return atomic_store.update_json(_path(config), lambda data: mutate(data["links"]), copy.deepcopy(EMPTY))


# -- who may share ---------------------------------------------------------------------------

def mode(config) -> str:
    """``off``, ``admins`` or ``users``; ``off`` without sign-in, and where the setting cannot be read."""
    from . import share_policy
    return share_policy.mode(config) if config.get("auth_enabled", False) else "off"


def may_share(config, user) -> bool:
    """Whether ``user`` may have links now: an administrator, or with ``users`` an account with the tick; never a restricted one."""
    from . import access, share_policy
    how = mode(config)
    if how == "off" or not user or user.startswith(PREFIX):
        return False
    if access.is_admin(user):
        return True
    return how == "users" and not access.is_restricted(user, config) and share_policy.ticked(config, user)


def _live(config, link, now) -> bool:
    """Whether ``link`` opens its dataset now: not ended, not waiting, its owner the same account with the same password, who may share and open it."""
    from . import access
    from .agent.tokens import account_of
    owner = link["owner"]
    return (link["state"] == "open" and now < link["ends"] and account_of(config, "user:" + owner) == link["account"]
            and may_share(config, owner) and access.store_error(config) is None and access.may_read(owner, link["path"]))


# -- a link's life ---------------------------------------------------------------------------

def _stamp(path) -> dict:
    """What the dataset is known by from now on; one that leads out of itself, or that cannot be judged, gets no link."""
    from . import share_stamp
    try:
        if share_stamp.leads_out(path):
            raise ShareError("leads_out")
    except share_stamp.TooLarge:
        raise ShareError("too_large") from None
    cheap, full = share_stamp.cheap(path), share_stamp.full(path)
    if full is None:
        raise ShareError("busy")
    if not full or cheap is None:
        raise ShareError("unreadable")
    from annzarro.core import freshness
    freshness.bump(path)            # a guest gets nothing that was read before the link opened: all that is kept for them goes by the generation
    return {"cheap": cheap, "full": full}


def make(config, owner, path, for_whom="", days=DAYS, first_only=True, view=None):
    """``(id, token)`` of a new link to the dataset ``path`` (its real path). The token is told here and never again."""
    from .agent.tokens import account_of
    if not may_share(config, owner):
        raise ShareError("may_not_share")
    if isinstance(days, bool) or not isinstance(days, int) or not 1 <= days <= MAX_DAYS:
        raise ShareError("bad_days")
    from . import share_usage, share_view
    if view is not None:
        try:
            view = share_view.cleaned(config, view, path)
        except share_view.ViewError as exc:
            raise ShareError(exc.code) from None
    stamp = _stamp(path)
    now, lid, token, gone = clock(), secrets.token_hex(8), secrets.token_urlsafe(32), []

    def add(links):
        if sum(1 for link in links.values() if link["owner"] == owner and link["state"] != ENDED and now < link["ends"]) >= MAX_LINKS:
            raise ShareError("too_many_links")
        gone[:] = _long_over(links, owner, now)
        for old in gone:
            del links[old]
        links[lid] = {"owner": owner, "account": account_of(config, "user:" + owner), "path": path, "token": _digest(token), "for": for_whom,
                      "made": now, "ends": now + days * DAY_S, "first_only": bool(first_only), "state": "open", "browsers": {}, "stamp": stamp}
    if view is not None:
        share_view.keep(config, lid, view)
    try:
        _update(config, add)
    except BaseException:
        share_view.forget(config, lid)
        raise
    for old in gone:
        share_view.forget(config, old)
    share_usage.forget(config, gone)
    return lid, token


def _long_over(links, owner, now) -> list:
    """The links of ``owner`` that are over and that their list need not show any more."""
    over = {lid: link.get("ended", link["ends"]) for lid, link in links.items()
            if link["owner"] == owner and (link["state"] == ENDED or link["ends"] <= now)}
    newest = sorted(over, key=over.get, reverse=True)
    return [lid for i, lid in enumerate(newest) if i >= KEEP_OVER or over[lid] < now - KEEP_OVER_S]


def _by_token(links, token):
    """The id of the link of ``token``, whether it opens or not, else None."""
    if not isinstance(token, str) or not _TOKEN.match(token):
        return None
    digest = _digest(token)
    return next((lid for lid, link in links.items() if hmac.compare_digest(link["token"], digest)), None)


def _opens(config, link, now) -> bool:
    """Whether ``link`` opens in one more browser."""
    return _live(config, link, now) and len(link["browsers"]) < (1 if link["first_only"] else MAX_BROWSERS)


def pressed(config, token):
    """``(what, the link)`` a press with ``token`` meets in this browser, before anything is used up: ``open_here`` or ``share_waits`` where it is the link the
    browser has already, ``another_open`` where it would take the place of one that is not over, ``not_open``, or None: it opens."""
    links, mine = read(config), _by_cookie(config)
    lid, waits = _by_token(links, token), had_one(config) == "share_waits"
    if lid is not None and mine and mine[0] == lid and waits:
        return "open_here" if requester(config) else "share_waits", links[lid]
    if lid is None or not _opens(config, links[lid], clock()):
        return "not_open", None
    return "another_open" if waits else None, links[lid]


def open_with(config, token, https=False):
    """``(id, cookie)`` for the browser that presses the button. Compared and used up in one step: of two at once one gets a link for the
    first browser. Every other token is ``not_open``, whatever it once was."""
    now, cookie = clock(), secrets.token_urlsafe(32)

    def take(links):
        lid = _by_token(links, token)
        if lid is None or not _opens(config, links[lid], now):
            raise ShareError("not_open")
        links[lid]["browsers"][_digest(cookie)] = {"opened": now, "last": now, "https": bool(https)}          # nothing of the machine
        return lid
    return _update(config, take), cookie


def spend(config, token) -> bool:
    """End the link of a token that crossed a network unprotected. Whether there was one."""
    lid = _by_token(read(config), token)
    return lid is not None and end(config, lid)


def end(config, lid, owner=None) -> bool:
    """End a link, for good; with ``owner`` only one of theirs."""
    def close(links):
        link = links.get(lid)
        if link is None or link["state"] == ENDED or (owner is not None and link["owner"] != owner):
            return False
        link["state"], link["ended"] = ENDED, clock()
        return True
    from . import share_view
    done = _update(config, close)
    if done:
        share_view.forget(config, lid)
    return done


def hold(config, lid, why) -> bool:
    """Let an open link wait for its owner; ``why``: ``replaced`` or ``leads_out``."""
    def wait(links):
        link = links.get(lid)
        if link is None or link["state"] != "open":
            return False
        link["state"], link["why"] = WAITS, why
        return True
    return _update(config, wait)


def put(config, said) -> None:
    """Write down ``{id: (state, why)}``: an open link waits, one that is not ended yet ends."""
    from . import share_view
    if not said:
        return

    def write(links):
        ended = []
        for lid, (state, why) in said.items():
            link = links.get(lid)
            if link is None or link["state"] == ENDED or (state == WAITS and link["state"] != "open"):
                continue
            link["state"], link["why"] = state, why
            if state == ENDED:
                link["ended"] = clock()
                ended.append(lid)
        return ended
    for lid in _update(config, write):
        share_view.forget(config, lid)


#: The datasets (by real path) a read led out of while their links could not be written, with the generation of what may be kept of them: no
#: guest reads them in this process until the links are written or that generation is over
_led_out: dict = {}


def left(config, root) -> None:
    """A file link in the dataset at the real path ``root`` leads out of it, whoever read there: its share links wait."""
    from annzarro.core import freshness
    _led_out[root] = freshness.generation(root)
    for lid, link in read(config).items():
        if link["path"] == root and link["state"] == "open":
            hold(config, lid, "leads_out")
    _led_out.pop(root, None)


def go_on(config, lid, owner=None) -> bool:
    """The owner lets a waiting link go on, to the dataset as it is now."""
    link = read(config).get(lid)
    if link is None or link["state"] != WAITS or (owner is not None and link["owner"] != owner):
        return False
    if not may_share(config, link["owner"]):
        raise ShareError("may_not_share")
    stamp = _stamp(link["path"])

    def resume(links):
        link = links.get(lid)
        if link is None or link["state"] != WAITS:
            return False
        if not may_share(config, link["owner"]):        # lost while the dataset was read
            raise ShareError("may_not_share")
        link["state"], link["stamp"] = "open", stamp
        link.pop("why", None)
        return True
    return _update(config, resume)


def look(config, user):
    """Whether the dataset of the guest ``user`` is still the one that was shared: None, or ``busy`` (its names are still being read) or
    :data:`WAITS` (it is not, or nobody can tell)."""
    from annzarro.core import freshness

    from . import share_stamp
    lid = user[len(PREFIX):]
    link = read(config).get(lid)
    if link is None:
        return None
    path, stamp = link["path"], link["stamp"]
    if path in _led_out and _led_out[path] == freshness.generation(path):       # what was read from outside may be kept in memory: no file would be opened, and no link met
        with contextlib.suppress(OSError):
            left(config, path)
        return WAITS
    now = share_stamp.cheap(path)
    if now is not None and now == stamp["cheap"]:
        return None
    if now is not None and now["number"] == stamp["cheap"]["number"] and not share_stamp.settled(path, now):
        return "busy"               # somebody may still be writing: judged once, when it stands still
    names, asked = now and [now["number"], now["names"]], link.get("anew") or [None, 0]
    if now is not None and names != [stamp["cheap"]["number"], stamp["cheap"]["names"]] and names != asked[0]:
        # another folder or file stands there, maybe with the old one's times, or the names were written anew, which no other time tells:
        # nothing remembered counts
        if clock() - asked[1] < ANEW_S:
            return "busy"
        freshness.bump(path)

        def note(links):
            if lid in links:
                links[lid]["anew"] = [names, clock()]
        _update(config, note)
    full = share_stamp.full(path) if now is not None else {}
    if full is None:
        return "busy"
    if not full or full != stamp["full"] or (not os.path.isdir(path) and share_stamp.leads_out(path)):
        hold(config, lid, "replaced")
        return WAITS
    if not share_stamp.settled(path, now):          # as shared so far, but somebody may still be writing: the next request judges again
        return None

    def keep(links):
        if lid in links:
            links[lid]["stamp"]["cheap"] = now
    with contextlib.suppress(OSError):          # not noted: the next request judges again
        _update(config, keep)
    return None


def touch(config) -> None:
    """Note the last use of this request's browser, for the owner's list."""
    lid, _, browser = _by_cookie(config)
    now, digest = clock(), _digest(request.cookies[cookie_name(config)])
    if now - browser["last"] < TOUCH_S:
        return

    def note(links):
        if digest in links.get(lid, {}).get("browsers", {}):
            links[lid]["browsers"][digest].update(last=now)
    _update(config, note)


def end_all(config) -> dict:
    """End every link that is not over yet; how many of each owner."""
    def close(links):
        now, ended = clock(), {}
        for lid, link in links.items():
            if link["state"] != ENDED and now < link["ends"]:
                link["state"], link["ended"] = ENDED, now
                ended[lid] = link["owner"]
        return ended
    from . import share_view
    ended = _update(config, close)
    for lid in ended:
        share_view.forget(config, lid)
    owners = list(ended.values())
    return {owner: owners.count(owner) for owner in sorted(set(owners))}


def has_open(config, user) -> bool:
    """Whether ``user`` has a link of this account that is not over: they see and end it also when they may make none."""
    from .agent.tokens import same_account
    now = clock()
    return any(link["owner"] == user and link["state"] != ENDED and now < link["ends"] and same_account(config, "user:" + user, link["account"])
               for link in read(config).values())


# -- the guest of a request ------------------------------------------------------------------

def cookie_name(config) -> str:
    """Browsers send a cookie to every port of a host name: each AnnZarro has one of its own."""
    from .agent.instance import instance_id
    return COOKIE + instance_id(config)[:8]


def cookie_sent() -> bool:
    """Whether the request holds a guest's cookie of any AnnZarro: asked before the sign-in's cookie is read (a reply that depends on that is kept nowhere)."""
    return any(name.startswith(COOKIE) for name in request.cookies)


def forget(response):
    """``response``, with which the browser drops its guest's cookie: a sign-in takes its place for good."""
    if cookie_sent():
        response.delete_cookie(cookie_name(current_app.config), path=request.script_root or "/")
    return response


def is_guest(user) -> bool:
    return isinstance(user, str) and user.startswith(PREFIX)


def protected(config, https=False) -> bool:
    """Whether this request may carry a guest's secret: https of the site's own, or this computer alone, or where the administrator allows plain http.
    ``https``: the browser opened the link over https, and its cookie then counts there only."""
    from . import share_policy
    if transport.site_https(request.environ, config):
        return True
    return not https and (transport.from_loopback() or share_policy.plain_http(config))


def _by_cookie(config):
    """``(id, link, browser)`` of the link this request's cookie belongs to, open or not, else None."""
    if not has_request_context() or not cookie_sent():
        return None
    sent = request.cookies.get(cookie_name(config), "")
    if not _TOKEN.match(sent):
        return None
    digest = _digest(sent)
    return next(((lid, link, link["browsers"][digest]) for lid, link in read(config).items() if digest in link["browsers"]), None)


def had_one(config):
    """Why the link this browser once opened does not open now: ``share_waits`` or ``share_ended``; None: it never opened one."""
    found = _by_cookie(config)
    return found and ("share_waits" if found[1]["state"] != ENDED and clock() < found[1]["ends"] else "share_ended")


def requester(config):
    """``guest:<link>`` where this request's cookie opens a link now, else None."""
    found = _by_cookie(config)
    if found is None:
        return None
    lid, link, browser = found
    return PREFIX + lid if protected(config, browser["https"]) and _live(config, link, clock()) else None


def dataset_of(user, config=None):
    """The real path of the one dataset of the guest ``user`` while the link is open, else None."""
    config = config or current_app.config
    link = read(config).get(user[len(PREFIX):]) if is_guest(user) else None
    return link["path"] if link is not None and _live(config, link, clock()) else None


def csrf_token() -> str:
    """The guest's own token for requests that are not GET: a keyed hash of the cookie, which no other site can read."""
    key = current_app.secret_key
    key = key.encode("utf-8") if isinstance(key, str) else key
    return hmac.new(key, b"annzarro-guest:" + request.cookies.get(cookie_name(current_app.config), "").encode("utf-8"), "sha256").hexdigest()


def csrf_ok() -> bool:
    from . import csrf
    return csrf.origin_ok() and hmac.compare_digest(request.headers.get(csrf.CSRF_HEADER, "").encode("utf-8"), csrf_token().encode("ascii"))
