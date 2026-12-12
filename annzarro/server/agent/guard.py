"""The two request guards of the agent interface (M2 contract, section 2; amendments 1 and 4).

Every agent rule uses exactly one of them, and no rule uses neither (the route-reach test walks the URL map to see it):

``open_route``   for ``hello`` and the proof-in-the-body routes: no sign-in, cookies ignored, they grant nothing by themselves.
``page_guard``   for the routes the user's page calls (and the stage document). The user is the signed-in session, or with login off
                 the owner who holds an owner token. A bearer token is never accepted here.
``agent_guard``  for ``/mcp`` and ``pair``. Only ``Authorization: Bearer azagt_...`` (a code for ``pair``); cookies are ignored; a
                 request a browser made on a page's behalf is refused.

The address a request comes from grants nothing. The one place an address is read is the transport rule: no token and no pairing over
plain HTTP from beyond loopback.
"""
from __future__ import annotations

import ipaddress
import re
from functools import wraps
from urllib.parse import urlsplit

from flask import current_app, g, jsonify, request, session

from annzarro.server import access, csrf
from . import owner
from .instance import HEADER as INSTANCE_HEADER

#: ``azagt_`` and 32 bytes in base64url without padding (43 characters).
BEARER = re.compile(r"^Bearer (azagt_[A-Za-z0-9_-]{43})$")
LOOPBACK_NAMES = ("127.0.0.1", "localhost", "::1")
WILDCARDS = ("", "0.0.0.0", "::", "*")


def refuse(code, status):
    response = jsonify({"error": code})
    response.status_code = status
    response.headers["Cache-Control"] = "no-store"
    return response


def is_loopback(address) -> bool:
    try:
        return ipaddress.ip_address((address or "").split("%")[0]).is_loopback
    except ValueError:
        return False


def _host_of(text):
    """The host name of a ``Host`` header value or an address, lower case, without port or brackets."""
    text = (text or "").strip().lower()
    if not text:
        return ""
    return (urlsplit(text if "//" in text else "//" + text).hostname or "")


def own_names(config) -> set:
    """The names this server answers to: the configured host, the host of ``agent.public_url`` and, when it listens on loopback (or on
    every address, which includes it), the loopback names. A name a proxy forwards is covered by ``agent.public_url``."""
    from annzarro.server.policy import agents as agent_settings
    names = set()
    host = _host_of(str(config.get("host") or ""))
    if host and host not in WILDCARDS:
        names.add(host)
    public = agent_settings.setting(config, "agent.public_url")
    if public and _host_of(public):
        names.add(_host_of(public))
    if host in LOOPBACK_NAMES or host in WILDCARDS or is_loopback(host):
        names.update(LOOPBACK_NAMES)
    return names


def _transport_ok() -> bool:
    return request.is_secure or is_loopback(request.remote_addr)


def pairing_state() -> str:
    """``hello``'s ``pairing`` field for this request: ``open``, or ``insecure`` when it came over plain HTTP from beyond loopback."""
    return "open" if _transport_ok() else "insecure"


def _no_cookies():
    """Evaluate the request as if it had no cookies: nothing later in this request may find a session in it. Flask opened the session
    when the request began, so its content is dropped below the dict's change tracking: the request sees an empty session and the
    browser's cookie is neither rewritten nor deleted."""
    request.environ.pop("HTTP_COOKIE", None)
    request.__dict__.pop("cookies", None)
    dict.clear(session._get_current_object())


def agent_guard(view=None, *, token=True):
    """Guard ``view`` as an agent-side route. ``token=False`` is for ``pair`` (a one-time code in the body instead of a bearer);
    ``token="optional"`` is for ``/mcp``, where a request without one reaches only what needs none, and a bad one is still refused."""
    def decorate(fn):
        @wraps(fn)
        def guarded(*args, **kwargs):
            # a request a page made (a form, a fetch, DNS rebinding carries Origin or Sec-Fetch-Site in every modern browser)
            if "Origin" in request.headers or "Sec-Fetch-Site" in request.headers:
                return refuse("browser_request", 403)
            if _host_of(request.host) not in own_names(current_app.config):
                return refuse("browser_request", 403)
            if not _transport_ok():
                return refuse("insecure_transport", 403)
            _no_cookies()
            g.agent_grant = None
            if token == "optional" and "Authorization" not in request.headers:
                pass                       # /mcp: ``initialize``, ``tools/list`` and the ``pair`` tool need no token; every other tool does
            elif token:
                match = BEARER.match(request.headers.get("Authorization", ""))
                if not match:
                    return refuse("unauthorized", 401)
                g.agent_bearer = match.group(1)
                from . import tokens
                g.agent_grant = tokens.authenticate(current_app.config, g.agent_bearer, request.remote_addr or "")
                if g.agent_grant is None:
                    return refuse("unauthorized", 401)
            return fn(*args, **kwargs)
        guarded._annzarro_agent_token = token
        return _mark(guarded, "agent")
    return decorate(view) if view is not None else decorate


def page_guard(view):
    """Guard ``view`` as a route of the user's page. See the module docstring; the user is ``g.agent_user`` (None for the owner)."""
    @wraps(view)
    def guarded(*args, **kwargs):
        if "Authorization" in request.headers:
            return refuse("bearer_not_accepted", 403)
        if current_app.config.get("auth_enabled", False):
            from annzarro.server.core import is_logged_in
            if not is_logged_in():
                return refuse("login_required", 401)
            if request.method not in csrf.SAFE_METHODS and not csrf.csrf_ok():
                csrf.log_refusal(session.get("user_id"))
                return csrf.refuse()
            g.agent_user = session.get("user_id")
        else:
            # a cookie never substitutes: only the header a page set itself from a key it was given
            if not owner.token_valid(current_app.config, request.headers.get(owner.HEADER)):
                return refuse("locked", 403)
            g.agent_user = None
        return view(*args, **kwargs)
    return _mark(guarded, "page")


def open_route(view, *, proof=False):
    """A route that grants nothing and needs no sign-in (``hello``), or whose body carries its own proof (``proof=True``: the owner key
    and the local handshake). Cookies are ignored, a bearer token is not accepted, and a request a foreign page made is refused."""
    @wraps(view)
    def guarded(*args, **kwargs):
        if "Authorization" in request.headers:
            return refuse("bearer_not_accepted", 403)
        if proof and not csrf.origin_ok():
            return refuse("browser_request", 403)
        _no_cookies()
        return view(*args, **kwargs)
    return _mark(guarded, "proof" if proof else "open")


def _mark(guarded, kind):
    guarded._annzarro_agent_guard = kind
    csrf.exempt(guarded)      # it does its own forgery check (page) or has no browser caller (agent)
    return access.gate("public")(guarded)


def guard_of(view):
    """``"page"``, ``"agent"`` or None: which guard wraps a view function."""
    return getattr(view, "_annzarro_agent_guard", None)


def add_instance_header(response):
    response.headers[INSTANCE_HEADER] = current_app.extensions["annzarro_agent"].instance
    return response
