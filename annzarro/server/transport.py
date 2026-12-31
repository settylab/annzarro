"""How a request reached this server: over HTTPS, from this computer, or over a network in plain HTTP.

One reading for everything that carries a secret: the agents' guard (``agent/guard.py``) and share links (``share_links.py``). A header
counts only where ``server.proxy_count`` declares the proxy that sets it."""
from __future__ import annotations

import ipaddress
import re
import ssl

from flask import current_app, request

from annzarro.utils.loopback import is_loopback

#: the headers from which gunicorn, by default, believes a loopback peer that the request came over HTTPS
SCHEME_HEADERS = ("X-Forwarded-Proto", "X-Forwarded-Protocol", "X-Forwarded-Ssl")
_FORWARDED_FOR = re.compile(r'for\s*=\s*"?(\[[0-9A-Fa-f:.%]+\]|[0-9A-Fa-f:.]+)', re.I)


def proxy_headers() -> bool:
    return any(h in ("forwarded", "x-real-ip", "via") or h.startswith("x-forwarded-")
               for h in (k.lower() for k in request.headers.keys()))


def from_loopback() -> bool:
    """Whether a request that is not TLS comes from this machine. A proxy nobody declared (``server.proxy_count`` 0) makes every remote client look like
    loopback, so a request that carries proxy headers then is not loopback; and behind a declared proxy a request without
    ``X-Forwarded-For`` does not say who its client is, so it is not loopback either (M2-CONTRACT 3h, L1)."""
    if current_app.config.get("proxy_count", 0):
        if "X-Forwarded-For" not in request.headers:
            return False
    elif proxy_headers():
        return False
    return is_loopback(request.remote_addr)


def site_https(environ, config) -> bool:
    """Whether the server terminates TLS itself, or ``server.proxy_count`` declares the proxy that says so. Stricter than
    ``request.is_secure``: gunicorn also believes a scheme header from a forwarder on this machine that nobody declared."""
    if environ.get("wsgi.url_scheme") != "https":
        return False
    if config.get("proxy_count", 0):
        return True
    sock = environ.get("gunicorn.socket") or environ.get("werkzeug.socket")
    return isinstance(sock, ssl.SSLSocket) or not any(f"HTTP_{h.upper().replace('-', '_')}" in environ for h in SCHEME_HEADERS)


def _shown_addresses():
    """Every address this request names as its client: the peer (behind a declared proxy, what the proxy forwarded) and the proxy
    headers' own."""
    yield request.remote_addr
    yield from request.headers.get("X-Forwarded-For", "").split(",")
    yield request.headers.get("X-Real-IP", "")
    yield from _FORWARDED_FOR.findall(request.headers.get("Forwarded", ""))


def _beyond_this_machine(text) -> bool:
    text = str(text or "").strip().strip("[]")
    if text.count(":") == 1:             # IPv4 with a port
        text = text.split(":")[0]
    try:
        ipaddress.ip_address(text.split("%")[0])
    except ValueError:
        return False                     # not an address: it names nobody
    return not is_loopback(text)


def exposed() -> bool:
    """Whether this request crossed a network unprotected: not TLS, and it names a client beyond this machine. Behind a declared proxy a
    request without ``X-Forwarded-For`` never came through the proxy and is refused only (M2-CONTRACT 3h, L2)."""
    if request.is_secure or (current_app.config.get("proxy_count", 0) and "X-Forwarded-For" not in request.headers):
        return False
    return any(_beyond_this_machine(a) for a in _shown_addresses())
