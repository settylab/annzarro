"""A per-run secret for the server that ``annzarro export`` starts for itself.

The export command runs a server on a loopback port for the length of one run. Without more, any local
user could read the dataset through that port meanwhile, bypassing the file's permissions. When the
``ANNZARRO_REQUIRE_TOKEN`` variable is set, every request must carry the same value in the
``X-AnnZarro-Token`` header or it is refused with 403, whatever the route (pages, scripts and data alike).
The command makes 32 random bytes for each run, hands them to the server in its environment and to its
browser as an extra header, so nothing else on the machine can use the port.

This is not an authentication mode for sites: it is read once at start, from the environment only.

The desktop app's own server (``ANNZARRO_ELECTRON_MODE=1``) uses the same variable and adds three things, so that
the window and "Open in Browser" can both reach it and nothing else can:

* **Host rule.** ``Host`` must be ``127.0.0.1:<the port the server listens on>``, whatever the route, so a page on
  another name that was rebound to the loopback address reads nothing.
* **Cookie.** A browser has no way to add the header. ``POST /api/v1/desktop/browser-ticket`` (which needs the header
  itself) returns a one-time ticket, valid ``TICKET_TTL`` seconds, and the browser is sent to
  ``/desktop/enter?t=<ticket>&next=<path>``. That route trades the ticket for ``annzarro_desktop_<port>``, an
  ``HttpOnly`` ``SameSite=Strict`` cookie holding a second per-run secret (never the header's token), and answers 303
  to ``next``. The header or the cookie opens every other route; a page request without either gets a short page
  that says to use Open in Browser, any other request a plain 403.
* ``GET /agent``, a fixed text for agents (``agent_text.py``), needs neither; the host rule holds for it too.
* The header (never the cookie) is also what ``desktop_owner.py`` accepts in place of a login for five admin routes of
  the Settings window, when login is off and the server is loopback only; every other admin route stays refused. The
  cookie opens none of the five (documented in ``docs/reference/http-api.md``, "Owner mode").
* Neither route exists, and nothing else changes, when the variable is not set or the server is not the desktop's.

Neither secret is ever written to a log, a URL or an error message, and both are compared in constant time.
"""

import hmac
import logging
import os
import re
import secrets
import threading
import time

from .listeners import on_entrance

HEADER = "X-AnnZarro-Token"
ENV = "ANNZARRO_REQUIRE_TOKEN"
EXTENSION = "annzarro_request_token"


#: Seconds a browser ticket stays valid, and how many may be waiting at once.
TICKET_TTL = 60
MAX_TICKETS = 16
TICKET_ROUTE = "/api/v1/desktop/browser-ticket"
ENTER_ROUTE = "/desktop/enter"

_FORBIDDEN_PAGE = (
    "<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\"><title>AnnZarro</title>"
    "<meta name=\"referrer\" content=\"no-referrer\"></head><body style=\"font-family:sans-serif;max-width:34em;margin:4em auto\">"
    "<h1>This address belongs to the AnnZarro desktop app</h1>"
    "<p>Choose <b>File &gt; Open in Browser</b> in the app to see this view in a browser.</p></body></html>\n")


def _equal(given, expected: bytes) -> bool:
    return hmac.compare_digest((given or "").encode("utf-8"), expected)


def _safe_next(value) -> bool:
    """A path on this server: one leading slash, no second slash or backslash, no control character."""
    return (isinstance(value, str) and value.startswith("/") and not value.startswith(("//", "/\\"))
            and "\\" not in value and not any(ord(c) < 32 or ord(c) == 127 for c in value))


_TICKET_PARAM = re.compile(r"([?&;]t=)[^&\s\"']*")


class RedactTicket(logging.Filter):
    """Write ``/desktop/enter?t=[redacted]`` wherever a request line with the browser ticket would be logged.

    The ticket sits in the query, which the servers' own access lines (werkzeug, gunicorn) print whole.
    Even single use and short lived, it is a credential, so no log keeps it.
    """

    def filter(self, record):
        try:
            message = record.getMessage()
        except Exception:                                  # a malformed record is not ours to judge
            return True
        if ENTER_ROUTE in message:
            record.msg = _TICKET_PARAM.sub(r"\1[redacted]", message)
            record.args = ()
        return True


#: Loggers of the servers that print request lines, and the handlers every other message goes through.
_REQUEST_LINE_LOGGERS = ("werkzeug", "gunicorn.access", "gunicorn.error", "waitress", "waitress.queue")


def _redact_logs():
    redact = RedactTicket()
    for name in _REQUEST_LINE_LOGGERS:
        logging.getLogger(name).addFilter(redact)
    for handler in logging.getLogger().handlers:
        handler.addFilter(redact)


def _desktop() -> bool:
    return os.environ.get("ANNZARRO_ELECTRON_MODE") == "1"


def install(app) -> bool:
    """Refuse requests without the token when ``ANNZARRO_REQUIRE_TOKEN`` is set; returns whether it is."""
    token = os.environ.get(ENV)
    if not token:
        return False
    expected = token.encode("utf-8")
    desktop = _desktop()
    from .agent_text import SPELLINGS as agent_text
    # for desktop_owner: whether a request carries the header token (the cookie is not offered, on purpose)
    app.extensions[EXTENSION] = {"desktop": desktop, "header_ok": lambda value: _equal(value, expected)}
    cookie_secret = secrets.token_urlsafe(32).encode("utf-8")
    tickets = {}                      # ticket -> time it expires (monotonic)
    lock = threading.Lock()

    def port_of(request):
        return str(request.environ.get("SERVER_PORT") or "")

    def cookie_name(request):
        return f"annzarro_desktop_{port_of(request)}"

    def refuse(request):
        from flask import Response
        if desktop and request.method in ("GET", "HEAD") and "text/html" in request.headers.get("Accept", ""):
            return Response(_FORBIDDEN_PAGE, status=403, mimetype="text/html")
        return Response("forbidden\n", status=403, mimetype="text/plain")

    @app.before_request
    def _require_token():
        from flask import request
        if on_entrance(request.environ):
            return None               # its routes ask for their own proof, and the token is not an agent's to have
        if desktop and request.environ.get("HTTP_HOST", "") != f"127.0.0.1:{port_of(request)}":   # the raw header, not a proxy-fixed one
            return refuse(request)
        if desktop and request.path == ENTER_ROUTE:
            return None               # trades a ticket, not a secret, for the cookie (below)
        if desktop and request.path in agent_text and request.method in ("GET", "HEAD"):
            return None               # the same few lines for everybody; an agent has no token to read them with
        if _equal(request.headers.get(HEADER, ""), expected):
            return None
        if desktop and _equal(request.cookies.get(cookie_name(request), ""), cookie_secret):
            return None
        return refuse(request)

    if desktop:
        _redact_logs()

        def mint():
            from flask import jsonify, request
            if not _equal(request.headers.get(HEADER, ""), expected):    # the cookie cannot mint more cookies
                return refuse(request)
            now = time.monotonic()
            with lock:
                for old in [t for t, until in tickets.items() if until <= now]:
                    del tickets[old]
                if len(tickets) >= MAX_TICKETS:
                    return jsonify({"error": "Too many tickets are waiting; use one first.", "reason": "ticket_limit"}), 429
                ticket = secrets.token_urlsafe(32)
                tickets[ticket] = now + TICKET_TTL
            response = jsonify({"ticket": ticket, "expires_in": TICKET_TTL})
            response.headers["Cache-Control"] = "no-store"
            return response

        def enter():
            from flask import Response, request
            given = request.args.get("t", "")
            target = request.args.get("next", "/")
            now = time.monotonic()
            valid = False
            with lock:
                for old in [t for t, until in tickets.items() if until <= now]:
                    del tickets[old]
                for held in list(tickets):                  # compare against each, in constant time
                    if _equal(given, held.encode("utf-8")):
                        valid = True
                        del tickets[held]                   # single use
            if not valid or not _safe_next(target):
                return refuse(request)
            response = Response(status=303)
            response.headers["Location"] = target
            response.headers["Referrer-Policy"] = "no-referrer"
            response.headers["Cache-Control"] = "no-store"
            response.set_cookie(cookie_name(request), cookie_secret.decode("utf-8"), httponly=True, samesite="Strict", path="/")
            return response

        from annzarro.server import access        # the route guard above is the gate; no dataset or user is involved
        app.add_url_rule(TICKET_ROUTE, "desktop_browser_ticket", access.gate("public")(mint), methods=["POST"])
        app.add_url_rule(ENTER_ROUTE, "desktop_enter", access.gate("public")(enter), methods=["GET"])

    return True
