"""Who may refresh a dataset: the policy key ``dataset.refresh`` (``all``, ``admins``, ``off``).

The key decides two things: whether the **Refresh dataset** button is shown (``can_refresh`` in ``GET /api/v1/auth/me``)
and whether ``POST /api/v1/data/refresh`` answers. It decides nothing else: the server's own detection of changed data
(freshness tokens, the gene statistics checks, the start) runs under every setting, and nothing under ``annzarro/core``
imports this module. ``off`` hides the button for administrators too; ``admins`` keeps it for them.

The YAML ceiling (``combine="restrict"``): the admin page can narrow what the configuration file says and never widen it.
Without login there is no admin page, so ``server.dataset_refresh`` or ``--no-dataset-refresh`` sets it.
"""
from __future__ import annotations

import logging
from typing import Optional, Tuple

from annzarro.server.policy.registry import Key, declare, policy_guide
from annzarro.server.policy.types import Enum

KEY = "dataset.refresh"
YAML = "server.dataset_refresh"
#: Most permissive first: the order ``restrict`` uses.
MODES = ("all", "admins", "off")

declare(Key(
    name=KEY, type=Enum(MODES, off=["off"], aliases={False: "off"}),   # an unquoted `off` in YAML is False
    default="all", scope="server", combine="restrict", area="data", config_path=YAML, client=False,
    guide=policy_guide(KEY, "deployment/admin.html"), label="Refresh dataset button",
    description="Whether users see the Refresh dataset button and may make the server read a dataset again from disk. "
                "A Refresh walks the dataset's files and makes every user's next read start from disk. Off hides the "
                "button for everyone, admins included; admins shows it to administrators only. The server's own change "
                "checks keep running. On by default."))


def message(code: str) -> str:
    """The sentence of a refusal. The ``off`` one names no server: the desktop app can show it."""
    return {"refresh_off": "Refresh dataset is turned off.",
            "refresh_admins_only": "Only administrators may refresh datasets on this server."}[code]


def configured_mode(config) -> Optional[str]:
    """What the operator set for ``server.dataset_refresh`` (YAML, ``--no-dataset-refresh``, environment); None when nobody did."""
    from annzarro.server.policy import config_lookup
    found, raw = config_lookup(config, YAML)
    if not found or raw is None:
        return None
    return "off" if raw is False else str(raw).strip().lower()


def effective_mode(config, user: Optional[str] = None) -> str:
    """The mode that applies for ``user`` on a running app (the admin's overlay included), else from the configuration."""
    from flask import current_app, has_app_context
    if has_app_context():
        from annzarro.server.policy import engine
        try:
            return str(engine(current_app._get_current_object()).resolve_all(user, [KEY])[KEY].value)
        except KeyError:
            pass
        except Exception as exc:
            # A stored policy that cannot be read fails closed, as the access model does for every other key (a broken
            # access.json gives non-admins the most restrictive values): off, not the YAML's value, which an admin may
            # have narrowed. auth/me still answers (can_refresh false); the route refuses.
            logging.getLogger(__name__).warning("%s: the stored policy could not be read (%s); treating it as off", KEY, exc)
            return "off"
    return configured_mode(config) or "all"


def refusal(mode: str, is_admin: bool, logged_in: bool) -> Optional[Tuple[str, str]]:
    """``(reason, message)`` when this requester may not refresh, else None.

    ``admins`` names nobody where login is off; it is refused at start, and here nobody passes it."""
    if mode == "off":
        return "refresh_off", message("refresh_off")
    if mode == "admins" and not (logged_in and is_admin):
        return "refresh_admins_only", message("refresh_admins_only")
    return None


def refusal_for_request(config) -> Optional[Tuple[str, str]]:
    """``refusal`` for the current requester."""
    from . import permissions
    user, is_admin = permissions.current_user()
    if user is not None and not is_admin and not _access_readable(config):
        # access.json says who is restricted or overridden; unreadable, every other reader fails closed for non-admins
        # (the access model's 503 access_unavailable, the most restrictive user layer), and so does this key
        return refusal("off", is_admin, True)
    return refusal(effective_mode(config, user), is_admin, user is not None)


def _access_readable(config) -> bool:
    """The access model's own reading of access.json (server/access.py ``store_error``, what the 503 uses)."""
    from . import access
    try:
        return access.store_error(config) is None
    except Exception:
        return False


def allowed(config) -> bool:
    """Whether the current requester has the Refresh dataset button."""
    return refusal_for_request(config) is None


def check_config(config) -> Optional[str]:
    """The error that stops the server from starting, or None: a value outside ``MODES``, or ``admins`` without login."""
    mode = configured_mode(config)
    if mode is not None and mode not in MODES:
        return f"{YAML}: {mode!r} is not one of {', '.join(MODES)}."
    if mode == "admins" and not _auth_enabled(config):
        return f"{YAML}: admins needs login (auth.enabled). Use all or off."
    return None


def _auth_enabled(config) -> bool:
    if "auth_enabled" in config:
        return bool(config.get("auth_enabled"))
    return bool((config.get("auth") or {}).get("enabled"))


def install(app) -> None:
    """Tell the core's notices whether the requester has the button (utils/refresh_words.py): read when a notice is built."""
    from flask import current_app, has_request_context

    from annzarro.utils import refresh_words

    def _offered() -> bool:
        return allowed(current_app.config) if has_request_context() else True

    refresh_words.set_reader(_offered)
