"""From a bearer token to a grant: the one place a token is checked (``guard.agent_guard`` calls it for every agent request)."""
from __future__ import annotations

from flask import current_app

from . import grants, store


def account_of(config, user):
    """The users-table id behind the user key ``user`` now, or None (the owner, or an account that is not there)."""
    if user == grants.OWNER:
        return None
    found = current_app.auth_manager.get_user(user[5:])
    return None if found is None else found.id


def account_current(config, user, since, account) -> bool:
    """Whether a grant or code of ``user``, made at ``since`` for the users-table id ``account``, still has its owner: the login mode
    fits and, with sign-in, the account exists, is the same one (not a later one of the name) and has had no new password since. Asked
    wherever a token or code is checked, so a users file edited by hand, or a removal that could not reach the agent store, ends it
    too. A grant without ``account`` was made before the id was kept."""
    if not grants.fits_mode(config, user):
        return False
    if user == grants.OWNER:
        return True
    held = account_of(config, user)
    return held is not None and account in (None, held) and current_app.auth_manager.session_is_current(user[5:], since)


def authenticate(config, bearer, address):
    """A copy of the live grant that ``bearer`` belongs to (pending or allowed; never an ended, expired or idle one), or None.
    Its last use and address are written at most every ``grants.TOUCH_S`` seconds."""
    now = grants.clock()
    found = grants.find(store.read(config), bearer, now)
    if found is None or not account_current(config, found["user"], found["created_ts"], found.get("account")):
        return None
    if grants.needs_touch(found, address, now):
        def touch(data):
            current = grants.find(data, bearer, now)
            if current is not None:
                grants.touch(current, address, now)
            return dict(current) if current is not None else None
        return store.update(config, touch)
    return dict(found)
