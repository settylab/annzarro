"""Which ``Host`` names a server without sign-in answers to.

A web page whose name is rebound to this machine's address reaches the server as a same-origin page: its requests carry the page's own
name in ``Host``, so the name is what gives it away. With sign-in the session cookie is bound to the real name and this rule is not
needed. Without it:

* a server that is **not hosted** (a loopback listener: the laptop, the desktop app) answers loopback names (``localhost``, a name
  ending in ``.localhost``) and IP literals, and judges the ``Host`` header as it arrived (a page can set ``X-Forwarded-Host`` itself);
* a **hosted** one (``server.hosted``, a network listener, gunicorn) also answers the machine's own names, the configured host, the host
  of ``agent.public_url`` and the names of ``server.allowed_hosts``. Behind a declared proxy the forwarded host is the one judged.

The port is never compared, and a missing or empty ``Host`` is refused. The check runs before any other, on every route.
"""
from __future__ import annotations

import ipaddress
import logging
import re

from flask import jsonify, request

from .listeners import by_key
from .permissions import is_shared

logger = logging.getLogger(__name__)

# ``name``, ``name:port``, ``[v6]`` or ``[v6]:port``: nothing else (no user, path, space or bare IPv6 address)
_HOST = re.compile(r"^(?:\[([0-9A-Fa-f:.]+(?:%[0-9A-Za-z_.-]+)?)\]|([0-9A-Za-z._-]+))(?::[0-9]{0,5})?$")
_WILDCARDS = ("", "0.0.0.0", "::", "*")


def host_name(host_header) -> str:
    """The name of a ``Host`` header value, lower case, without port or brackets; '' when it is missing or not a host."""
    match = _HOST.match(host_header) if isinstance(host_header, str) else None
    return (match.group(1) or match.group(2)).lower() if match else ""


def _is_ip(name) -> bool:
    try:
        ipaddress.ip_address(name.split("%")[0])
        return True
    except ValueError:
        return False


def _own_names(config) -> set:
    """The names a hosted server is reached by, beyond the loopback names and IP literals."""
    from urllib.parse import urlsplit
    from annzarro.server.agent.guard import _machine_names      # one list of the machine's names for both Host rules
    names = set(_machine_names())
    configured = str(config.get("host") or "").strip().lower()
    if configured not in _WILDCARDS:
        names.add(configured)
    listed = config.get("allowed_hosts") or []
    for entry in [listed] if isinstance(listed, str) else listed:
        entry = str(entry).strip()
        names.add(host_name(entry) or entry.lower())
    from annzarro.server.policy import agents as agent_settings
    public = agent_settings.setting(config, "agent.public_url")
    if public:
        names.add((urlsplit(public).hostname or "").lower())
    names.discard("")
    return names


def allowed_host(config, host_header) -> bool:
    """Whether a request with this ``Host`` header value is answered. Always true where sign-in is on."""
    if config.get("auth_enabled", False):
        return True
    name = host_name(host_header)
    if not name:
        return False
    if name == "localhost" or name.endswith(".localhost") or _is_ip(name):
        return True
    return is_shared(config) and name in _own_names(config)


def arrived(environ):
    """The ``Host`` a request arrived with, before ``ProxyFix`` put the forwarded one in its place; None when it had none."""
    return environ.get("werkzeug.proxy_fix.orig", {}).get("HTTP_HOST", environ.get("HTTP_HOST"))


def answered(config, environ) -> bool:
    """Whether the request of ``environ`` came under a name this server answers to: the one judgement of the rule, for every route
    (:func:`_check`) and for the signed requests of agents, which are taken before the application (``agent/signed_way.py``)."""
    # behind a declared proxy, ProxyFix has put the forwarded host into the environment
    return allowed_host(config, environ.get("HTTP_HOST") if is_shared(config) else arrived(environ))


def _check():
    from flask import current_app
    if by_key(request.environ):
        return None            # the entrance, where no browser gets in, or a signed request, whose name was judged before it came here
    if answered(current_app.config, request.environ):
        return None
    if "annzarro_agent" in current_app.extensions:
        from annzarro.server.agent.guard import spend_exposed
        spend_exposed()            # a secret that crossed the network in clear is spent, whatever name it was sent to (3h, L2)
    response = jsonify({"error": "unknown_host"})
    response.status_code = 403
    response.headers["Cache-Control"] = "no-store"
    return response


def install(app) -> None:
    """Refuse an unknown ``Host`` before anything else looks at the request: call this before any other ``before_request``."""
    if not app.config.get("auth_enabled", False):
        app.before_request(_check)
