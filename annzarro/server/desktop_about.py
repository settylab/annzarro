"""The desktop app's About window page, ``GET /desktop/about``.

The app menu's About opens a small window of its own (``annzarro/desktop/electron/about-window.js``) that loads this page:
the content of the web page's About dialog (``templates/_about_body.html``, one source for both) without any dataset
UI. It is not an admin route and needs no owner rights, but like every desktop page it needs the run's token (the
outer gate of ``request_token``, which answers 403 without it). It is registered only when the desktop shell started the
server (``ANNZARRO_ELECTRON_MODE=1`` with the token); elsewhere the route does not exist and About is the dialog.
"""

from flask import current_app, render_template

from . import access

ROUTE = "/desktop/about"
ENDPOINT = "desktop_about"


def about_page():
    """The page: no inline script (the Content-Security-Policy allows scripts from this server only)."""
    from .admin.guard import _harden, with_csp
    response = current_app.make_response(
        render_template("desktop_about.html", app_name=current_app.config.get("app_name", "AnnZarro")))
    return _harden(with_csp(response))


def register_page(app):
    """Add ``/desktop/about`` on a server the desktop shell started."""
    from . import request_token
    info = app.extensions.get(request_token.EXTENSION)
    if info and info.get("desktop"):
        # public to the access layer (it reads no data); the run's token is the outer gate
        app.add_url_rule(ROUTE, ENDPOINT, access.gate("public")(about_page), methods=["GET"])
