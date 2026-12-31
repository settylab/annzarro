"""The administrator's settings of share links (:mod:`share_links`): who may make one, and whether one works over plain http."""
from __future__ import annotations

import logging

from annzarro.server.policy.registry import Key, declare, policy_guide
from annzarro.server.policy.types import Bool, Enum

LINKS, TICK, HTTP = "share.links", "share.links.user", "share.plain_http"
#: Most permissive first: the order ``restrict`` uses.
MODES = ("users", "admins", "off")
_GUIDE = "deployment/admin.html"

declare(Key(
    name=LINKS, type=Enum(MODES, off=["off"], aliases={False: "off"}), default="admins", scope="server", area="features",
    config_path="server.share_links", client=False, guide=policy_guide(LINKS, _GUIDE), label="Share links without sign-in",
    description="Who may make a link that opens one dataset to anybody who has it, without an account. admins: administrators; users: also each account "
                "with the setting below; off: nobody, and every such link stops at once. Default admins. It does nothing without sign-in."))
declare(Key(
    name=TICK, type=Bool(), default=False, scope="user", area="features", client=False, guide=policy_guide(TICK, _GUIDE),
    label="May make share links",
    description="Whether this account may make links that open one dataset to anybody who has them, where share links are set to users. An account that sees "
                "only granted datasets never may. Off by default."))
declare(Key(
    name=HTTP, type=Bool(), default=False, scope="config", restart=True, area="features", config_path="server.share_links_http", client=False,
    guide=policy_guide(HTTP, _GUIDE), label="Share links over plain HTTP",
    description="Whether a share link may be made and opened over plain HTTP from another computer. Others on the network can then read the link, use it "
                "and see the data. Off by default: such a link works over HTTPS, or on this computer alone."))


def _now(user, key):
    from flask import current_app
    from annzarro.server.policy import engine
    return engine(current_app._get_current_object()).resolve_all(user, [key])[key].value


def mode_now() -> str:
    """As :func:`mode`; raises where the setting cannot be read."""
    return str(_now(None, LINKS))


def ticked_now(user) -> bool:
    """As :func:`ticked`; raises where the setting cannot be read."""
    return _now(user, TICK) is True


def _value(user, key, closed):
    try:
        return _now(user, key)
    except Exception as exc:        # a stored setting that cannot be read is the closed one
        logging.getLogger(__name__).warning("%s: the setting could not be read (%s); it counts as %s", key, exc, closed)
        return closed


def mode(config) -> str:
    return str(_value(None, LINKS, "off"))


def ticked(config, user) -> bool:
    return _value(user, TICK, False) is True


def plain_http(config) -> bool:
    return _value(None, HTTP, False) is True
