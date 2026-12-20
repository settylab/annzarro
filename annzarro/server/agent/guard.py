"""The two request guards of the agent interface (M2 contract, section 2; amendments 1 and 4).

Every agent rule uses exactly one of them, and no rule uses neither (the route-reach test walks the URL map to see it):

``open_route``   for ``hello`` and the proof-in-the-body routes: no sign-in, cookies ignored, they grant nothing by themselves.
``page_guard``   for the routes the user's page calls (and the stage document). The user is the signed-in session, or with login off
                 the owner who holds an owner token, or where ``agent.visitors`` is on a visitor (:mod:`.visitor_routes`). A bearer token is never accepted here.
``agent_guard``  for ``/mcp`` and ``pair``. Only ``Authorization: Bearer azagt_...`` (a code for ``pair``); cookies are ignored; a
                 request a browser made on a page's behalf is refused. On the entrance only the key of the client certificate, and for
                 a request that :mod:`.signed_way` built from a signed message only the key that signed it.

The address a request comes from grants nothing. The one place an address is read is the transport rule: a server without sign-in
takes no token and no pairing over plain HTTP from beyond loopback. A server with sign-in takes them wherever it takes the sign-in
itself (:func:`accepts_plain_http`), and gives such a grant a shorter lifetime (``grants.mark_plain_http``).
"""
from __future__ import annotations

import ipaddress
import json
import logging
import re
import ssl
from functools import wraps
from urllib.parse import urlsplit

from flask import abort, current_app, g, jsonify, request, session

from annzarro.server import access, csrf, listeners
from annzarro.server.policy import agents as settings
from annzarro.utils.loopback import is_loopback
from annzarro.utils.plain_http import PLAIN_HTTP_NOTE, UNDECLARED_PROXY, UNDECLARED_PROXY_NOTE
from . import datasets, owner

logger = logging.getLogger(__name__)
#: the warning about an undeclared proxy is logged once a process
_warned_undeclared_proxy = False
from .instance import HEADER as INSTANCE_HEADER

#: ``azagt_`` and 32 bytes in base64url without padding (43 characters).
BEARER = re.compile(r"^Bearer (azagt_[A-Za-z0-9_-]{43})$")
SESSION_HEADER = "Mcp-Session-Id"
SESSION = re.compile(r"^(azmcp_[A-Za-z0-9_-]{43})$")
LOOPBACK_NAMES = ("127.0.0.1", "localhost", "::1")


def _bearer_sent() -> bool:
    """Whether the request carries the ``Bearer`` scheme. Other schemes are ignored: a proxy in front may use HTTP Basic."""
    return re.match(r"^\s*bearer(\s|$)", request.headers.get("Authorization", ""), re.I) is not None


def refuse(code, status, **more):
    response = jsonify({"error": code, **more})
    response.status_code = status
    response.headers["Cache-Control"] = "no-store"
    return response


PROOF_BODY = 4096          # the largest body of a proof route
MAX_DEPTH = 200            # chosen: deeper JSON than any route reads


def _unfit(value) -> bool:
    """A lone surrogate anywhere (it cannot be written or hashed as UTF-8), or nesting beyond ``MAX_DEPTH``."""
    stack = [(value, 0)]
    while stack:
        item, depth = stack.pop()
        if depth > MAX_DEPTH:
            return True
        if isinstance(item, str):
            try:
                item.encode("utf-8")
            except UnicodeEncodeError:
                return True
        elif isinstance(item, dict):
            stack.extend((v, depth + 1) for pair in item.items() for v in pair)
        elif isinstance(item, list):
            stack.extend((v, depth + 1) for v in item)
    return False


def bad_request(code="bad_request", status=400):
    abort(refuse(code, status))


def body(limit=None) -> dict:
    """The request's JSON object, or ``{}`` when it sent none. A body over ``limit`` bytes is ``413 too_large``; one too deep to parse or
    holding a lone surrogate is ``400 bad_request`` (M2-CONTRACT 3h, L7)."""
    if limit is not None and ((request.content_length or 0) > limit or len(request.get_data()) > limit):
        bad_request("too_large", 413)
    try:
        found = request.get_json(silent=True)
    except RecursionError:
        bad_request()
    if _unfit(found):
        bad_request()
    return found if isinstance(found, dict) else {}


def _host_of(text):
    """The host name of a ``Host`` header value or an address, lower case, without port or brackets."""
    text = (text or "").strip().lower()
    if not text:
        return ""
    return (urlsplit(text if "//" in text else "//" + text).hostname or "")


def _machine_names() -> set:
    """The machine's own name and fully qualified name, lower case (looked up once: they do not change while the server runs)."""
    global _MACHINE
    if _MACHINE is None:
        import socket
        names = set()
        for lookup in (socket.gethostname, socket.getfqdn):
            try:
                names.add(lookup().strip().lower())
            except OSError:
                pass
        _MACHINE = {n for n in names if n}
    return _MACHINE


_MACHINE = None


def _is_ip_literal(host) -> bool:
    try:
        ipaddress.ip_address(host.split("%")[0])
        return True
    except ValueError:
        return False


def host_known(config, host) -> bool:
    """Whether ``host`` (a ``Host`` header value, the port never compared) is a name this server answers to: a loopback name, any IP
    literal (DNS rebinding needs a name the attacker controls, and an address is none), the configured host when it is a name, the
    machine's own name and fully qualified name, the host of ``agent.public_url`` and the names of ``server.allowed_hosts`` (all from the Host
    rule's own list, ``host_rule._own_names``). Behind a declared proxy ``request.host`` is the
    host the proxy forwarded (``ProxyFix``) and it is compared with this same list: the presence of ``X-Forwarded-Host`` admits nothing."""
    from annzarro.server.host_rule import _own_names
    name = _host_of(host)
    if not name:
        return False
    if name in LOOPBACK_NAMES or _is_ip_literal(name):
        return True
    return name in _own_names(config)      # the one list of the Host rule: the machine's names, the configured host, `agent.public_url`, `server.allowed_hosts`


#: ``reason`` of an ``unknown_host`` whose forwarded name is known and whose own is not
PROXY_HOST = "proxy_host"


def host_refusal(config, environ, host):
    """What an agent route answers to a request under a name this server does not know, as JSON; None where the name is known. ``host``: the
    request's, behind a declared proxy the forwarded one. **Where the server is not shared, the name the request arrived with has to be
    known too**: a web page can send ``X-Forwarded-Host`` itself."""
    from annzarro.server import host_rule, permissions
    from annzarro.utils.host_words import hw
    if not host_known(config, host):
        return {"error": "unknown_host"}
    if "werkzeug.proxy_fix.orig" in environ and not permissions.is_shared(config) and not host_known(config, host_rule.arrived(environ)):
        return {"error": "unknown_host", "reason": PROXY_HOST, "message": hw("proxyHostUnknown")}
    return None


def asked_host_refusal():
    """:func:`host_refusal` of this request."""
    return host_refusal(current_app.config, request.environ, request.host)


def _refused_host():
    """The Host rule of the agent routes: the refusal, or None. Not on the entrance: an agent knows AnnZarro by its key there, whatever name
    it dialled."""
    refusal = None if listeners.by_key(request.environ) else asked_host_refusal()
    return refusal and refuse(refusal.pop("error"), 403, **refusal)


def _proxy_headers() -> bool:
    return any(h in ("forwarded", "x-real-ip", "via") or h.startswith("x-forwarded-")
               for h in (k.lower() for k in request.headers.keys()))


def _from_loopback() -> bool:
    """Whether a request that is not TLS comes from this machine. A proxy nobody declared (``server.proxy_count`` 0) makes every remote client look like
    loopback, so a request that carries proxy headers then is not loopback; and behind a declared proxy a request without
    ``X-Forwarded-For`` does not say who its client is, so it is not loopback either (M2-CONTRACT 3h, L1)."""
    if current_app.config.get("proxy_count", 0):
        if "X-Forwarded-For" not in request.headers:
            return False
    elif _proxy_headers():
        return False
    return is_loopback(request.remote_addr)


#: the headers from which gunicorn, by default, believes a loopback peer that the request came over HTTPS
_SCHEME_HEADERS = ("X-Forwarded-Proto", "X-Forwarded-Protocol", "X-Forwarded-Ssl")


def _https() -> bool:
    """Whether an agent's request counts as HTTPS: the server terminates TLS itself, or ``server.proxy_count`` declares the proxy
    that says so. Stricter than the session cookie's ``Secure`` flag, which follows ``request.is_secure`` alone: gunicorn also
    believes a scheme header from a forwarder on this machine that nobody declared."""
    return listeners.on_entrance(request.environ) or _site_https(request.environ, current_app.config)


def _site_https(environ, config) -> bool:
    if environ.get("wsgi.url_scheme") != "https":
        return False
    if config.get("proxy_count", 0):
        return True
    sock = environ.get("gunicorn.socket") or environ.get("werkzeug.socket")
    return isinstance(sock, ssl.SSLSocket) or not any(f"HTTP_{h.upper().replace('-', '_')}" in environ for h in _SCHEME_HEADERS)


def transport() -> str:
    """``https`` (:func:`_https`), ``loopback`` (not TLS, from this machine: an SSH tunnel ends here too) or ``http`` (plain HTTP from
    anywhere else)."""
    if _https():
        return "https"
    return "loopback" if _from_loopback() else "http"


def undeclared_proxy() -> bool:
    """Whether a proxy that ``server.proxy_count`` does not declare says this request came over HTTPS. **Advice only**: it names the
    cause in a refusal, in ``hello`` and the pair result, and once in the log; no decision reads it."""
    global _warned_undeclared_proxy
    if current_app.config.get("proxy_count", 0) or request.headers.get("X-Forwarded-Proto", "").strip().lower() != "https" or _https():
        return False
    if not _warned_undeclared_proxy:
        _warned_undeclared_proxy = True
        logger.warning("Agents: a request says X-Forwarded-Proto: https, but server.proxy_count is 0, so it counts as plain HTTP. "
                       "If a proxy in front of AnnZarro holds the certificate, set server.proxy_count.")
    return True


def accepts_plain_http(config) -> bool:
    """Agents follow the login's transport rule (operator, 2026-12-13, item 13): a server with sign-in takes pairing and tokens over
    plain HTTP, unless ``auth.cookie_secure`` is forced on, which refuses the sign-in itself there. Without sign-in: never."""
    if not config.get("auth_enabled", False):
        return False
    return str(config.get("cookie_secure", "auto")).strip().lower() not in ("true", "yes", "1", "on")


def _transport_ok() -> bool:
    """Whether this request's transport may carry a secret here."""
    return transport() != "http" or accepts_plain_http(current_app.config)


_FORWARDED_FOR = re.compile(r'for\s*=\s*"?(\[[0-9A-Fa-f:.%]+\]|[0-9A-Fa-f:.]+)', re.I)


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
    """Whether this request crossed a network unprotected where the server does not take that: not TLS, and it names a client beyond
    this machine. Behind a declared proxy a request without ``X-Forwarded-For`` never came through the proxy and is refused only
    (M2-CONTRACT 3h, L2). A server that accepts plain HTTP (sign-in on) spends nothing."""
    if accepts_plain_http(current_app.config):
        return False
    if request.is_secure or (current_app.config.get("proxy_count", 0) and "X-Forwarded-For" not in request.headers):
        return False
    return any(_beyond_this_machine(a) for a in _shown_addresses())


def _sent_secrets():
    """``(kind, value)`` of every secret this request presents: ``agent`` (bearer or MCP session), ``owner``, ``code`` and ``key``."""
    match = BEARER.match(request.headers.get("Authorization", ""))
    if match:
        yield "agent", match.group(1)
    match = SESSION.match(request.headers.get(SESSION_HEADER, ""))
    if match:
        yield "agent", match.group(1)
    if request.headers.get(owner.HEADER):
        yield "owner", request.headers[owner.HEADER]
    if request.method != "POST" or (request.content_length or 0) > 1024 * 1024:
        return
    try:
        sent = request.get_json(silent=True)
        if isinstance(sent, dict) and sent.get("method") == "tools/call":            # the ``pair`` tool over MCP
            sent = sent["params"]["arguments"] if sent["params"]["name"] == "pair" else None
    except (RecursionError, KeyError, TypeError):
        return
    if isinstance(sent, dict):
        for kind in ("code", "key"):
            if isinstance(sent.get(kind), str):
                yield kind, sent[kind]


SENT_UNPROTECTED = 'The token of "{name}" was sent over an unprotected connection and was ended. Pair again.'


def spend_exposed() -> None:
    """A secret that arrived over an unprotected connection from beyond this machine is spent: whoever carried it may hold it. Only
    presenting the secret itself does this, so nobody can end another's (M2-CONTRACT 3h, L2)."""
    if not exposed():
        return
    from . import activity, grants, limits, pairing, store, views
    config = current_app.config
    for kind, value in list(_sent_secrets()):
        if kind == "agent" and grants.find(store.read(config), value, grants.clock()) is not None:
            def end(data, value=value):
                grant = grants.find(data, value, grants.clock())
                if grant is None:
                    return None
                grants.revoke(data, grant["user"], grant["id"])
                return dict(grant)
            ended = store.update(config, end)
            if ended:
                views.drop(config, ended["user"])
                activity.record(config, user=ended["user"], text=activity.phrase(SENT_UNPROTECTED, name=ended["name"]),
                                action="agent.token_exposed", grant=ended["id"], agent=ended["name"], via="agent",
                                address=request.remote_addr)
        elif kind == "owner" and not config.get("auth_enabled", False):
            owner.revoke_token(config, value)
        elif kind == "key" and not config.get("auth_enabled", False):
            owner.forget_key(config, value)
        elif kind == "code":
            try:
                holder, found, wait = pairing.look(config, store.read(config), value, grants.clock())  # the code's limit, before the hash
                if holder is None:
                    found = None
            except limits.Unavailable:
                wait = limits.WINDOW_S
            if wait is not None:        # no try to be had (used up, or not countable): an exposed code is still never left live
                found = pairing.uncounted(store.read(config), value, grants.clock())
            if found is not None:
                def void(data, found=found):
                    user, _ = pairing.redeem(data, found, grants.clock())
                    return user
                store.update(config, void)


def _insecure_transport():
    """``403 insecure_transport``, with ``reason`` where an undeclared proxy is why."""
    response = refuse("insecure_transport", 403)
    if undeclared_proxy():
        response.set_data(json.dumps({"error": "insecure_transport", "reason": UNDECLARED_PROXY}))
    return response


def _transport_refusal():
    spend_exposed()
    return _insecure_transport()


def transport_fields() -> dict:
    """What ``hello`` and a pair result say of the transport: ``transport``; where the server takes plain HTTP and this request
    used it, ``transport_note``, one sentence for the agent to relay; and ``transport_reason`` where an undeclared proxy is why."""
    found = transport()
    why = undeclared_proxy()
    note = found == "http" and accepts_plain_http(current_app.config)
    return {"transport": found, **({"transport_reason": UNDECLARED_PROXY} if why else {}),
            **({"transport_note": UNDECLARED_PROXY_NOTE if why else PLAIN_HTTP_NOTE} if note else {})}


def pairing_state() -> str:
    """``hello``'s ``pairing`` field for this request: ``insecure`` when it came over plain HTTP from beyond loopback on a server that
    does not take that (said first), else
    ``unknown_host`` when its name would be refused on agent routes, else ``open``."""
    if not _transport_ok():
        return "insecure"
    return "unknown_host" if asked_host_refusal() else "open"


def _no_cookies():
    """Evaluate the request as if it had no cookies: nothing later in this request may find a session in it. Flask opened the session
    when the request began, so its content is dropped below the dict's change tracking: the request sees an empty session and the
    browser's cookie is neither rewritten nor deleted."""
    request.environ.pop("HTTP_COOKIE", None)
    request.__dict__.pop("cookies", None)
    dict.clear(session._get_current_object())


def way_of(environ, config) -> str:
    """How a request of an agent came, in the words the page shows (:mod:`.key_check`)."""
    from . import key_check
    if listeners.SIGNED in environ:
        return environ[listeners.SIGNED].way        # said before its headers were left out
    if listeners.on_entrance(environ):
        return key_check.ENCRYPTED
    return key_check.SITE_HTTPS if _site_https(environ, config) else key_check.HTTP


def way_in_use() -> str:
    return way_of(request.environ, current_app.config)


def _by_key():
    """The agent's key is the proof, never a token or a session id: on the entrance the key of the client certificate, else the one that
    signed the request. The refusal, also of its protection version, or None with the key's grant in ``g.agent_grant``."""
    from annzarro.agent.versions import HEADER
    from . import certificates, key_check, versions
    signed, shown = request.environ.get(listeners.SIGNED), request.environ.get(listeners.PEER_CERT)
    if not signed and not shown:
        return refuse("no_certificate", 401)
    _no_cookies()
    g.agent_session, g.agent_grant, key = None, None, signed.key if signed else certificates.key_in(shown)
    if key and key_check.live(current_app.config, key):         # before its use is written: a request refused for its version is none
        wrong = versions.refusal(current_app.config, request.headers.get(HEADER))
        if wrong:
            return refuse(wrong[1].pop("error"), wrong[0], **wrong[1])
    g.agent_grant, refused = key_check.of_key(current_app.config, key, request.remote_addr or "", way_in_use()) if key else (None, None)
    if g.agent_grant is not None:
        return None
    return refuse(refused.code, 401, **({"why": refused.why} if refused.why else {})) if refused else refuse("unknown_agent", 401)


def agent_guard(view=None, *, token=True):
    """Guard ``view`` as an agent-side route. ``token=False`` is for ``pair`` (a one-time code in the body instead of a bearer);
    ``token="optional"`` is for ``/mcp``, where a request without one reaches only what needs none, and a bad one is still refused."""
    def decorate(fn):
        @wraps(fn)
        def guarded(*args, **kwargs):
            if not listeners.by_key(request.environ) and not _transport_ok():
                spend_exposed()
            # a request a page made (a form, a fetch, DNS rebinding carries Origin or Sec-Fetch-Site in every modern browser)
            if "Origin" in request.headers or "Sec-Fetch-Site" in request.headers:
                return refuse("browser_request", 403)
            if listeners.by_key(request.environ):
                refused = _by_key()
                return refused if refused is not None else fn(*args, **kwargs)
            refused = _refused_host()
            if refused is not None:
                return refused
            if not _transport_ok():
                return _insecure_transport()
            _no_cookies()
            g.agent_grant = None
            g.agent_session = None
            if token:
                from . import tokens
                address = request.remote_addr or ""
                if "Authorization" in request.headers:
                    match = BEARER.match(request.headers["Authorization"])
                    if not match:
                        return refuse("unauthorized", 401)
                    g.agent_bearer = match.group(1)
                    g.agent_grant = tokens.authenticate(current_app.config, g.agent_bearer, address, plain_http=transport() == "http")
                    if g.agent_grant is None or g.agent_grant.get("session"):
                        return refuse("unauthorized", 401)
                elif SESSION_HEADER in request.headers:
                    # an MCP session id (the ``pair`` tool binds a grant to it): it reaches what a token reaches, and the same rules hold
                    match = SESSION.match(request.headers[SESSION_HEADER])
                    if not match:
                        return refuse("unauthorized", 401)
                    g.agent_session = match.group(1)
                    found = tokens.authenticate(current_app.config, g.agent_session, address, plain_http=transport() == "http")
                    if found is not None and found.get("session"):
                        g.agent_grant = found
                elif token is True:
                    return refuse("unauthorized", 401)
                if g.agent_grant is None and token is True:
                    return refuse("unauthorized", 401)      # /mcp ("optional"): a request without a grant reaches only what needs none
            return fn(*args, **kwargs)
        guarded._annzarro_agent_token = token
        return _mark(guarded, "agent")
    return decorate(view) if view is not None else decorate


def page_guard(view=None, *, visitors=False):
    """Guard ``view`` as a route of the user's page. See the module docstring. ``g.agent_key`` is the user key, ``g.agent_user`` the login name
    (None without sign-in). ``visitors``: whether it is a visitor's route too; a route that does not say so is not."""
    if view is None:
        return lambda fn: page_guard(fn, visitors=visitors)

    @wraps(view)
    def guarded(*args, **kwargs):
        if not _transport_ok():
            spend_exposed()
        if _bearer_sent():
            return refuse("bearer_not_accepted", 403)
        if current_app.config.get("auth_enabled", False):
            from annzarro.server.core import is_logged_in
            if not is_logged_in():
                return refuse("login_required", 401)
            if request.method not in csrf.SAFE_METHODS and not csrf.csrf_ok():
                csrf.log_refusal(session.get("user_id"))
                return csrf.refuse()
            g.agent_user = session.get("user_id")
            from . import accounts, grants
            g.agent_key = grants.user_key(g.agent_user)
            accounts.purge_strangers(current_app.config, g.agent_key)
        elif not request.headers.get(owner.HEADER) and settings.visitors_on(current_app.config):     # an owner token, good or not, wins
            from . import visitor_routes
            refused = visitor_routes.admit(visitors)
            if refused is not None:
                return refused
        else:
            # a cookie never substitutes: only the header a page set itself from a key it was given
            if not _transport_ok():
                return _insecure_transport()     # the owner token is stronger than an agent token
            if not owner.token_valid(current_app.config, request.headers.get(owner.HEADER)):
                return refuse("locked", 403)
            g.agent_user, g.agent_key = None, "owner"           # grants.OWNER
            g.agent_page = owner.page_name(request.headers[owner.HEADER])       # the activity says which page decided
        with datasets.showing(g.agent_user):
            return view(*args, **kwargs)
    guarded._annzarro_visitors = visitors
    return _mark(guarded, "page")


def open_route(view, *, proof=False, host=False, browser=True):
    """A route that grants nothing and needs no sign-in (``hello``), or whose body carries its own proof (``proof=True``: the owner key
    and the local handshake; ``host`` is implied). Cookies are ignored and a bearer token is not accepted. ``host=True`` refuses a name
    this server does not answer to (:func:`host_refusal`). ``browser=False`` is for the routes only programs call (``local/*``, ``prove``):
    a request a page made is refused, whatever its origin; a proof route a page does call (``POST owner``) takes its own origin only."""
    @wraps(view)
    def guarded(*args, **kwargs):
        if proof and not _transport_ok():
            spend_exposed()
        if _bearer_sent():
            return refuse("bearer_not_accepted", 403)
        if not browser and ("Origin" in request.headers or "Sec-Fetch-Site" in request.headers):
            return refuse("browser_request", 403)
        refused = _refused_host() if proof or host else None
        if refused is not None:
            return refused
        if proof and browser and not csrf.origin_ok():
            return refuse("browser_request", 403)
        if proof and not _transport_ok():
            return _insecure_transport()
        _no_cookies()
        return view(*args, **kwargs)
    return _mark(guarded, "proof" if proof else "open")


def own_checks(view):
    """Mark a route that makes its checks itself and reads the session (``cannot_start``: open_route would drop the cookies)."""
    return _mark(view, "open")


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
