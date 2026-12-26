"""Which ``Host`` names a server without sign-in answers to.

This keeps other web sites from using the server through a visitor's browser. A server without sign-in answers only to localhost, IP
addresses, ``server.host``, the names of ``server.allowed_hosts`` and, when it is shared, the machine's own names. Behind a declared proxy (``server.proxy_count``) the forwarded
name and the one that arrived must both be known. The host of
``agent.public_url`` is one of its names too.

With sign-in the session cookie is bound to the real name, and nothing is checked. ``server.host_check: false`` turns the check off.
The agent routes have a check of their own as well (``agent/guard.py``), which neither turns off.
"""
import functools
import ipaddress
import logging
import re
import socket
from urllib.parse import urlsplit

from flask import Response, current_app, jsonify, request

from annzarro.agent import wire
from .listeners import by_key
from .permissions import is_shared

logger = logging.getLogger(__name__)

# A name or [IPv6 address], then perhaps a port. Nothing else counts as a name, so a name is safe in HTML, YAML and a shell line.
_HOST = re.compile(r"(?:\[([0-9a-f:.]+)\]|([0-9a-z_](?:[0-9a-z_.-]{0,251}[0-9a-z_])?)\.?)(?::[0-9]*)?")


def host_name(host_header) -> str:
    """The name in a ``Host`` header, lower case, without the port; '' when there is none."""
    match = _HOST.fullmatch((host_header or "").lower())
    return (match[1] or match[2]) if match else ""


@functools.cache
def _machine_names() -> frozenset:
    name = host_name(socket.gethostname())
    return frozenset({name, name.split(".")[0], host_name(socket.getfqdn())})


def _own_names(config) -> set:
    from .policy import agents
    names = {host_name(str(name)) for name in [config.get("host"), *(config.get("allowed_hosts") or []),
                                               urlsplit(agents.setting(config, "agent.public_url") or "").netloc]}
    return names | _machine_names() if is_shared(config) else names


def allowed_host(config, host_header) -> bool:
    name = host_name(host_header)
    try:
        ipaddress.ip_address(name)
        return True
    except ValueError:
        return bool(name) and (name == "localhost" or name.endswith(".localhost") or name in _own_names(config))


_PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8"><title>AnnZarro: unknown name</title></head>
<body style="font-family:sans-serif;max-width:42em;margin:3em auto;padding:0 1em;overflow-wrap:anywhere">
<h1>This server does not know the name {name}</h1>
<p>It has no sign-in, so it answers only to its own names. If you run it and gave it this name, add the name to the
configuration file, under <code>server:</code>, and start it again:</p>
<pre>server:
  allowed_hosts: ["{name}"]</pre></body></html>
"""


def _refuse(name):
    logger.warning("Refused a request for the name %s. If you gave this server that name, add it: server.allowed_hosts: [\"%s\"] "
                   "or ANNZARRO_SERVER_ALLOWED_HOSTS=%s", name, name, name)
    if f"{request.path}/".startswith((wire.MCP_PATH + "/", wire.API + "/", "/agent/")):
        response = jsonify({"error": "unknown_host"})           # an agent's program reads the code
    elif "text/html" in request.headers.get("Accept", "") and not request.path.startswith(("/api/", "/static/")):
        response = Response(_PAGE.format(name=name), mimetype="text/html")
    else:
        response = jsonify({"error": f"This server does not know the name {name}. Whoever runs it can add it to server.allowed_hosts.",
                            "reason": "unknown_host"})
    response.status_code = 403
    response.headers["Cache-Control"] = "no-store"
    return response


def arrived(environ):
    """The ``Host`` a request arrived with, before ``ProxyFix`` put the forwarded one in its place; None when it had none."""
    return environ.get("werkzeug.proxy_fix.orig", environ).get("HTTP_HOST")


def checked(config) -> bool:
    return bool(config.get("host_check", True) and not config.get("auth_enabled", False))


def unknown(config, environ):
    """The first name of the request of ``environ`` this server does not answer to, as it was sent ('' for none), or None: the one judgement
    of the rule, for every route and for the signed requests of agents, which are taken before the application (``agent/signed_way.py``)."""
    if checked(config):
        for header in (arrived(environ), environ.get("HTTP_HOST")):
            if not allowed_host(config, header):
                return header or ""
    return None


def _check():
    if by_key(request.environ):
        return None             # the entrance, where no browser gets in, or a signed request, whose name was judged before it came here
    header = unknown(current_app.config, request.environ)
    if header is None:
        return None
    if "annzarro_agent" in current_app.extensions:
        from .agent.guard import spend_exposed
        spend_exposed()         # a secret that crossed the network in clear is spent, whatever name it was sent to
    return _refuse(host_name(header) or "name.example.org")


def install(app) -> None:
    """Call this before any other ``before_request``."""
    if checked(app.config):
        app.before_request(_check)
