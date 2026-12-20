"""From a bearer token to a grant: the one place a token is checked (``guard.agent_guard`` calls it for every agent request)."""
from __future__ import annotations

from annzarro.server.policy import agents as settings

from . import grants, store


def account_of(config, user):
    """What names the account behind the user key ``user`` now: ``[users-table id, when its password was set]``, or None (the owner
    or a visitor of a server without sign-in, or an account that is not there). It is stored with each grant, code, view, drawing, proposal and
    activity line, and compared as it is: no clock is read."""
    if user == grants.OWNER or grants.is_visitor(user):
        return None
    manager = config.get("AUTH_MANAGER")        # absent without sign-in, where a signed-in user's leftover grant is nobody's
    found = None if manager is None else manager.get_user(user[5:])
    return None if found is None else [found.id, found.password_changed_at]


def _same_id(account, held) -> bool:
    """Whether the record's ``account`` names the id of ``held``: the same value of the same type (``True`` and ``1.0`` are not ``1``)."""
    return isinstance(account, list) and bool(account) and type(account[0]) is type(held[0]) and account[0] == held[0]


def same_account(config, user, account) -> bool:
    """Whether a record kept under ``user`` with ``account`` is of the account of that name that exists now (a new password does
    not make it another's)."""
    if user == grants.OWNER or grants.is_visitor(user):
        return True
    held = account_of(config, user)
    return held is not None and _same_id(account, held)      # anything else is nobody's


def account_current(config, user, account) -> bool:
    """Whether a grant or code of ``user``, made for ``account``, still has its owner: the login mode fits and, with sign-in, the
    account is the same one and has had no new password since. Asked wherever a token or code is checked, so a users file edited by
    hand, or a change that could not reach the agent store, ends it too."""
    if not grants.fits_mode(config, user):
        return False
    if user == grants.OWNER:
        return True
    if grants.is_visitor(user):
        return user in store.read(config).get("visitors", {})
    held = account_of(config, user)
    return held is not None and _same_id(account, held) and account == held


def authenticate(config, bearer, address, *, plain_http=False):
    """A copy of the live grant that ``bearer`` belongs to (pending or allowed; never an ended, expired or idle one), or None.
    Its last use and address are written at most every ``grants.TOUCH_S`` seconds. The first use over plain HTTP (``plain_http``)
    is written at once and shortens the grant's lifetimes (``grants.mark_plain_http``)."""
    now = grants.clock()
    found = grants.find(store.read(config), bearer, now)
    if found is None or not account_current(config, found["user"], found.get("account")):
        return None
    mark = plain_http and found.get("http_since_ts") is None
    if mark or grants.needs_touch(found, address, now):
        def touch(data):
            current = grants.find(data, bearer, now)
            if current is not None:
                grants.touch(current, address, now)
                if mark:
                    grants.mark_plain_http(current, now, *settings.http_lifetimes(config))
            return dict(current) if current is not None else None
        return store.update(config, touch)
    return dict(found)


def reapply_http_limits(config):
    """At a start: the configured plain-HTTP lifetimes on every grant that has them (the settings take a restart to change)."""
    if not any(g.get("http_since_ts") is not None for g in store.read(config)["grants"].values()):
        return
    max_s, idle_s = settings.http_lifetimes(config)

    def run(data):
        for grant in data["grants"].values():
            if grant.get("http_since_ts") is not None:
                grants.apply_http_limits(grant, max_s, idle_s)
    store.update(config, run)
