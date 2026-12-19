"""The owner of the desktop app's own server, for the Settings window.

With login off there are no admins, and every admin route answers 404 ``admin_requires_login``. The desktop app's
Settings window needs five of them. **Owner mode** lets the holder of the run's token, sent in the header
``X-AnnZarro-Token``, use exactly those five and nothing else.

It is decided once, when the app is built (``decide``), and kept in ``app.extensions``; no request reads the
environment. It is on only when all of these hold:

* ``ANNZARRO_ELECTRON_MODE=1`` and ``ANNZARRO_REQUIRE_TOKEN`` is set (``request_token`` installed its desktop branch);
* login is off;
* the users file has an absolute location (the app's ``--state-dir`` gives it one; the admin state, with the
  overlay and audit file, lives beside it);
* the server is not hosted (``confinement.is_hosted``: no ``server.hosted``, a loopback bind host) and has no
  ``server.proxy_count``.

When both variables are set and login is on or the server is shared, one ``SECURITY`` line is logged and owner mode stays off (a relative users file logs a plain warning).

**A second secret for changes.** Every app window holds the run token (the shell adds it to each request to the server),
so a script in one could call the five routes. An unsafe request (PUT, POST, DELETE) also needs ``X-AnnZarro-Settings``,
equal to ``ANNZARRO_SETTINGS_TOKEN``, which the shell adds only to the Settings window's own requests. Without the
variable, or with a wrong value, the answer is ``403`` ``settings_window_only``. A GET needs the run token alone.

**The header, never the cookie.** ``request_token`` also lets the Open in Browser cookie through its outer gate, but
the cookie is sent to every other program on 127.0.0.1 in that browser. Here only the header counts
(``is_owner_request``), so a page in a browser opens none of the five. The guard (``admin/guard.py``) does the
rest: Origin and JSON for unsafe methods, a rate limit keyed on the owner, no CSRF token or re-authentication
(there is no session to hold one and no password to ask for).

``OWNER_ENDPOINTS`` is the whole list; ``test_desktop_owner.py`` pins it, so a sixth view fails there.

The desktop view of the policy (the shown keys, the choices, the words) is ``desktop_policy.py``; ``admin/settings.py``
applies it when ``is_owner_mode(app)``.
"""

import hmac
import logging
import os

from flask import current_app, render_template, request

logger = logging.getLogger(__name__)

EXTENSION = "annzarro_desktop_owner"
#: The name audit records carry for a change made by the owner.
ACTOR = "owner (desktop)"
PAGE_ROUTE = "/desktop/settings"
PAGE_ENDPOINT = "desktop_settings"
HEADER = "X-AnnZarro-Token"
#: The second per-run secret: only the Settings window sends it (the shell adds it by the window), and an unsafe owner
#: request needs it, so a script in any other app window, which holds the run token, cannot change a setting.
SETTINGS_HEADER = "X-AnnZarro-Settings"
SETTINGS_ENV = "ANNZARRO_SETTINGS_TOKEN"
SETTINGS_EXTENSION = "annzarro_desktop_owner_settings"

#: The five views that take ``owner=True``, by endpoint. The page itself is registered only in owner mode.
OWNER_ENDPOINTS = (PAGE_ENDPOINT, "admin.policy", "admin.health", "admin.cache_clear", "admin.text_index_rebuild")

BROWSER_MESSAGE = "Settings are in the AnnZarro app. Choose Settings... in its menu."


def decide(app):
    """Decide owner mode for ``app`` (once, after its configuration is final) and return it."""
    from . import confinement, request_token
    from .permissions import LOCAL_HOSTS
    info = app.extensions.get(request_token.EXTENSION)
    on = False
    if info and info.get("desktop"):
        config = app.config
        problems = []
        if config.get("auth_enabled", False):
            problems.append("login is on")
        elif confinement.is_hosted(config) or config.get("proxy_count", 0):
            problems.append("the server is shared or behind a proxy")
        elif str(config.get("host") or "127.0.0.1") not in LOCAL_HOSTS:
            # an explicit server.hosted: false overrides a network bind host in is_hosted; the bind decides here
            problems.append(f"the server listens on {config.get('host')}, not on the loopback address")
        elif not os.path.isabs(config.get("user_file") or "users.json"):
            # the overlay, audit file and health snapshots go beside the users file; a relative one resolves
            # into the installed package, so without the app's --state-dir there is nowhere fit to write
            logger.warning("The desktop Settings window is off: the users file (%r) has no absolute location, so "
                           "settings would be written inside the program files. Start the server with --state-dir.",
                           config.get("user_file") or "users.json")
            app.extensions[EXTENSION] = False
            return False
        if problems:
            logger.warning("SECURITY: the desktop Settings window is off because %s. The admin routes keep requiring "
                           "login, and the run's token opens none of them.", " and ".join(problems))
        else:
            on = True
            secret = (os.environ.get(SETTINGS_ENV) or "").encode("utf-8")
            # read here, once; never logged. Without it no unsafe owner request is allowed (settings_window_only)
            app.extensions[SETTINGS_EXTENSION] = (lambda value: hmac.compare_digest((value or "").encode("utf-8"), secret)) if secret else None
            logger.info("Desktop owner mode: the run's token opens the Settings window's five admin routes")
    app.extensions[EXTENSION] = on
    return on


def is_owner_mode(app=None):
    app = app or current_app
    return bool(app.extensions.get(EXTENSION, False))


def is_owner_request():
    """Whether this request is the owner's: owner mode, and the header token (never the cookie)."""
    if not is_owner_mode():
        return False
    from . import request_token
    info = current_app.extensions.get(request_token.EXTENSION)
    return bool(info) and info["header_ok"](request.headers.get(HEADER, ""))


def is_settings_request():
    """Whether this request carries the second secret, the Settings window's alone (constant-time compare)."""
    check = current_app.extensions.get(SETTINGS_EXTENSION)
    return bool(check) and check(request.headers.get(SETTINGS_HEADER, ""))


def settings_page():
    """GET /desktop/settings: the admin shell without a user, a sign-out or a CSRF token. No inline script
    (the guard's CSP allows scripts from this server only)."""
    from .admin.guard import with_csp
    return with_csp(current_app.make_response(
        render_template("desktop_settings.html", app_name=current_app.config.get("app_name", "AnnZarro"))))


def register_page(app):
    """Add ``/desktop/settings``, in owner mode only (elsewhere the route does not exist)."""
    if not is_owner_mode(app):
        return
    from .admin.guard import require_admin
    app.add_url_rule(PAGE_ROUTE, PAGE_ENDPOINT, require_admin(owner=True)(settings_page), methods=["GET"])
