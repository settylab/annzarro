"""Which ``Host`` names a server without sign-in answers to.

This keeps other web sites from using the server through a visitor's browser. A server without sign-in answers only to localhost, IP
addresses, ``server.host``, the names of ``server.allowed_hosts`` and, when it is shared, the machine's own names. Behind a declared proxy (``server.proxy_count``) the forwarded
name and the one that arrived must both be known.

With sign-in the session cookie is bound to the real name, and nothing is checked. ``server.host_check: false`` turns the check off.
"""
import functools
import ipaddress
import logging
import re
import socket

from flask import Response, current_app, jsonify, request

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
    listed = config.get("allowed_hosts") or []
    names = {host_name(str(name)) for name in [config.get("host"), *([listed] if isinstance(listed, str) else listed)]}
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
  allowed_hosts: ["{name}"]</pre>
<p>or start it with the name:</p>
<pre>ANNZARRO_SERVER_ALLOWED_HOSTS={name} annzarro start</pre>
<p>Names that are listed already have to stay in the list.</p></body></html>
"""


@functools.lru_cache(maxsize=100)      # once for each name
def _log(name):
    logger.warning("Refused a request for the name %s. If you gave this server that name, add it: server.allowed_hosts: [\"%s\"] "
                   "or ANNZARRO_SERVER_ALLOWED_HOSTS=%s", name, name, name)


def _refuse(name):
    _log(name)
    if "text/html" in request.headers.get("Accept", "") and not request.path.startswith(("/api/", "/static/")):
        response = Response(_PAGE.format(name=name), mimetype="text/html")
    else:
        response = jsonify({"error": "unknown_host", "message": f"This server does not know the name {name}. Whoever runs it can add it to "
                                                                "server.allowed_hosts."})
    response.status_code = 403
    response.headers["Cache-Control"] = "no-store"
    return response


def _check():
    environ = request.environ
    arrived = environ.get("werkzeug.proxy_fix.orig", environ).get("HTTP_HOST")
    for header in (arrived, environ.get("HTTP_HOST")):
        if not allowed_host(current_app.config, header):
            return _refuse(host_name(header) or "name.example.org")


def install(app) -> None:
    """Call this before any other ``before_request``."""
    if app.config.get("host_check", True) and not app.config.get("auth_enabled", False):
        app.before_request(_check)
