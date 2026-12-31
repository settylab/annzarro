"""The entrance: the address agents connect to (contract 0.10.0, section 4).

A second listener beside the page's, on the same addresses and a port of its own, with TLS 1.3, AnnZarro's own key (``identity.py``) and
a client certificate that is asked for and optional. It serves the same application behind a filter that knows a handful of routes.

:func:`prepare` (from ``agent._start``) makes the key and takes the port, :meth:`Entrance.start` serves and :meth:`Entrance.close` ends
it (both from ``run_server``). Only a process that says it will serve (``listeners.SERVES_ENTRANCE``) opens one.

**Anybody who reaches the port can connect**, so what one connection may cost is bounded here. The handshake runs in the connection's own
thread, never in the accept loop. Headers must be complete ``HEADER_DEADLINE_S`` after the connection began, whatever arrives meanwhile;
without the key of an allowed agent so must the body. ``MAX_CONNECTIONS`` at once, of which ``MAX_STRANGERS`` without such a key and
``MAX_OF_ONE_KEY`` of one; one more is closed at once. A certificate alone lifts nothing: an agent the user removed still has one. One request for each connection: each is its own handshake and its own proof.

**What the page's side believes is not believed here.** A proxy's headers, cookies and tokens are taken out of every request, and the
application is called inside the parts that read them (``core.configure_app``). Two entries of the request's environment say where it
came from (``listeners.ENTRANCE``, ``listeners.PEER_CERT``); headers arrive there as ``HTTP_...`` and cannot set them.
"""
from __future__ import annotations

import errno
import io
import logging
import os
import socket
import threading
import time
from functools import partial
from urllib.parse import urlsplit

from werkzeug.serving import BaseWSGIServer, WSGIRequestHandler
from werkzeug.wrappers import Response

from annzarro.agent import version1, wire
from annzarro.agent.versions import HEADER
from annzarro.server import admin, listeners
from annzarro.server.policy import agents as settings
from annzarro.utils.loopback import is_loopback

from . import certificates, entrance_key, guard, identity, key_check, mcp, owner, reach

logger = logging.getLogger(__name__)

#: ``app.extensions`` key of the :class:`Entrance`
EXTENSION = "annzarro_agent_entrance"

HEADER_DEADLINE_S = 10      # from the connection's begin, the handshake included
MAX_CONNECTIONS = 64
MAX_STRANGERS = 48          # of these, connections without the key of an allowed agent (none has shown it before its handshake ended)
MAX_OF_ONE_KEY = 12         # chosen: of these, connections of one agent
SILENCE_S = 60              # chosen: how long one read or write may wait after that
STRANGER_BODY = guard.PROOF_BODY
MAX_HEAD = 64 * 1024        # chosen: the request line and all headers together; Python alone allows 100 lines of 64 kB
PORTS_TRIED = 16            # after the page's own
LAST_PORT_FILE = "agent-last-entrance-port"

#: every route of the entrance. Their handlers are the application's own and know the listener only through ``guard``.
ROUTES = frozenset({("GET", wire.HELLO_PATH), ("POST", wire.COLLECT_PATH), ("GET", wire.GUIDE_PATH), ("POST", wire.MCP_PATH)})
#: and, without sign-in, for programs on this computer
LOCAL_ROUTES = frozenset({("POST", wire.LOCAL_HELLO_PATH), ("POST", wire.LOCAL_UNLOCK_PATH), ("POST", wire.LOCAL_CONNECT_PATH)})

_NOT_BELIEVED = ("HTTP_FORWARDED", "HTTP_X_REAL_IP", "HTTP_COOKIE", "HTTP_AUTHORIZATION", "HTTP_X_ANNZARRO_TOKEN")


# ---- who is connected --------------------------------------------------------------------------------------------------------------

class _Place:
    def __init__(self, sock):
        self.socket = sock
        self.deadline = time.monotonic() + HEADER_DEADLINE_S
        self.shown = False              # a certificate came, whoever's
        self.agent = None               # the key in it, where an allowed agent's

    def limit(self) -> None:
        """No wait of its thread lasts longer than what is left of its time: not every system wakes a thread that waits (:meth:`_Places.end_late`)."""
        left = SILENCE_S if self.deadline is None else self.deadline - time.monotonic()
        if left <= 0:
            raise TimeoutError("The connection had its time.")
        self.socket.settimeout(left)

    def complete(self) -> None:
        """The request is here, or an allowed agent's headers are: from now on only silence ends it."""
        self.deadline = None
        self.limit()


class _Places:
    """The connections of all addresses together."""

    def __init__(self):
        self._lock = threading.Lock()
        self._held = set()

    def take(self, sock):
        """A place for a new connection, or None when there is none."""
        with self._lock:
            if len(self._held) >= MAX_CONNECTIONS or sum(p.agent is None for p in self._held) >= MAX_STRANGERS:
                return None
            place = _Place(sock)
            self._held.add(place)
            return place

    def is_agent(self, place, key) -> bool:
        """The place is of an allowed agent's ``key`` from now on; False where that agent has as many as it may."""
        with self._lock:
            if sum(p.agent == key for p in self._held) >= MAX_OF_ONE_KEY:
                return False
            place.agent = key
            return True

    def leave(self, place) -> None:
        """Before its socket is closed: the number of a closed one may already be another connection's."""
        with self._lock:
            self._held.discard(place)

    def any(self) -> bool:
        with self._lock:
            return bool(self._held)

    def end_all(self) -> None:
        with self._lock:
            for place in self._held:
                place.deadline = 0
        self.end_late()

    def end_late(self) -> None:
        """Wake every thread whose connection had its time; the thread then closes it."""
        with self._lock:
            now = time.monotonic()
            for place in self._held:
                deadline = place.deadline       # read once: the connection's own thread takes it away when its request is complete
                if deadline is not None and now >= deadline:
                    try:
                        socket.socket.shutdown(place.socket, socket.SHUT_RDWR)      # not SSLSocket's, which takes the TLS state away
                    except OSError:
                        pass


# ---- one request -------------------------------------------------------------------------------------------------------------------

class _Reads(io.RawIOBase):
    """What the connection sends. Its limit is set before each read: one set once would begin again with every byte that comes late."""

    def __init__(self, place):
        self._place = place

    def readable(self):
        return True

    def readinto(self, buffer):
        self._place.limit()
        return self._place.socket.recv_into(buffer)


class _Head:
    """The connection's reader, which ends a request whose lines before the body are longer than ``MAX_HEAD`` together."""

    def __init__(self, file):
        self._file, self._left = file, MAX_HEAD
        self.read, self.close = file.read, file.close

    def readline(self, size):
        line = self._file.readline(min(size, self._left + 1))
        self._left -= len(line)
        if self._left < 0:
            raise ConnectionAbortedError("The headers are too large.")
        return line


class _Handler(WSGIRequestHandler):
    disable_nagle_algorithm = True

    def __init__(self, request, client_address, server, place):
        self.place, self.body = place, b""
        super().__init__(request, client_address, server)

    def setup(self):
        super().setup()
        self.rfile.close()
        self.rfile = _Head(io.BufferedReader(_Reads(self.place)))

    def version_string(self):
        return "AnnZarro"

    def log(self, type, message, *args):
        logger.debug("Agent entrance: " + message.rstrip(), *args)         # strangers write these lines

    def send_response(self, *args, **kw):
        """Every answer to an allowed agent announces AnnZarro's next key, a refusal too: a paused agent must learn it as well."""
        super().send_response(*args, **kw)
        if self.place.agent:
            for name, value in self.server.door.headers().items():
                self.send_header(name, value)

    def run_wsgi(self):
        """The headers are complete. The body is read here, whole, so that nothing is read for this connection afterwards."""
        try:
            urlsplit(self.path)
            odd = self.request_version == "HTTP/0.9"       # no headers, and no answer with a status
        except ValueError:                                 # werkzeug would raise it, and the log would hold a traceback for each
            odd = True
        if odd:
            self.close_connection = True
            return
        if self.place.agent:
            self.place.complete()
        refused = self._read_body()
        if refused == 0:
            self.close_connection = True
            return
        self.place.complete()
        self.rfile.close()
        self.rfile = io.BytesIO()
        if refused:
            self.send_error(refused)
            return
        del self.headers["Expect"]          # answered when the headers were read
        super().run_wsgi()

    def _read_body(self):
        """None, the status that refuses the body, or 0 where the client went away in the middle of it."""
        if "Transfer-Encoding" in self.headers:
            return 411
        said = self.headers.get("Content-Length", "0").strip()
        if not (said.isascii() and said.isdigit()) or len(said) > 18:
            return 400
        length = int(said)
        if length > (mcp.MAX_BODY if self.place.agent else STRANGER_BODY):
            return None if self.place.shown else 413         # an agent that has ended is told so, without its body being read
        self.body = self.rfile.read(length)
        return None if len(self.body) == length else 0

    def make_environ(self):
        environ = super().make_environ()
        for name in [n for n in environ if n in _NOT_BELIEVED or n.startswith("HTTP_X_FORWARDED_")]:
            del environ[name]
        environ["wsgi.url_scheme"] = "https"            # werkzeug goes by a context of the server's own, and here each connection has one
        said = self.headers.get_all(HEADER, [])
        if len(said) > 1:                       # werkzeug makes one list of two
            environ["HTTP_" + HEADER.upper().replace("-", "_")] = " ".join(said)
        environ["wsgi.input"] = io.BytesIO(self.body)
        if "CONTENT_LENGTH" in environ:         # said twice, it could be another number than the one that was read
            environ["CONTENT_LENGTH"] = str(len(self.body))
        environ[listeners.ENTRANCE] = True
        environ[listeners.PEER_CERT] = self.connection.getpeercert(binary_form=True)
        return environ


def _filter(app, sign_in):
    """``app`` for the routes of the entrance; everything else is answered here."""
    def answer(environ, start_response):
        asked = (environ["REQUEST_METHOD"], environ["PATH_INFO"])
        if "HTTP_ORIGIN" in environ or "HTTP_SEC_FETCH_SITE" in environ:
            reply = _refusal("browser_request", 403)
        elif asked in ROUTES or (asked in LOCAL_ROUTES and not sign_in and is_loopback(environ["REMOTE_ADDR"])):
            reply = app
        else:
            reply = _refusal("not_found", 404)
        return reply(environ, start_response)
    return answer


def _refusal(code, status):
    return Response(f'{{"error": "{code}"}}\n', status=status, mimetype="application/json", headers={"Cache-Control": "no-store"})


def _agent_of(config, certificate):
    """The key in the certificate, where it is an allowed agent's now; else None."""
    key = certificates.key_in(certificate)
    return key.digest if key and key_check.live(config, key) else None


class _Server(BaseWSGIServer):
    """One address of the entrance."""
    multithread = True

    def __init__(self, listening, app, door, places, agent_of, config):
        host, port = listening.getsockname()[:2]
        self._closing = threading.RLock()
        super().__init__(host, port, app, handler=_Handler, fd=listening.fileno())        # takes a copy of the socket
        listening.close()
        self.socket.setblocking(False)      # workers share it: where another one was faster, accept() must not wait for the next connection
        self.door = door                    # its context is not given to the base class, which would shake hands in the accept loop
        self.places, self.agent_of = places, agent_of
        self.config = config

    def server_close(self):
        """The loop's thread and the stop both call this. Python marks a socket closed before the system closes it, so without the lock the
        second would return while the port is still open."""
        with self._closing:
            super().server_close()

    def service_actions(self):
        if settings.turned_off(self.config):
            self.places.end_all()
        self.places.end_late()              # at every turn of the accept loop, twice a second at least

    def process_request(self, request, client_address):
        place = None if settings.turned_off(self.config) else self.places.take(request)
        if place is None:
            request.close()
            return
        try:
            threading.Thread(target=self._serve, args=(place, request, client_address), daemon=True, name="agent-connection").start()
        except RuntimeError:                # no thread to be had
            self.places.leave(place)
            request.close()

    def _serve(self, place, sock, client_address):
        try:
            place.socket = sock = self.door.context().wrap_socket(sock, server_side=True, do_handshake_on_connect=False)
            place.limit()                   # counted for the whole handshake
            sock.do_handshake()
            if version1.agreed(sock):
                shown = sock.getpeercert(binary_form=True)
                place.shown = shown is not None
                key = shown and self.agent_of(shown)
                if not key or self.places.is_agent(place, key):
                    _Handler(sock, client_address, self, place)
        except OSError as error:            # a failed handshake too
            logger.debug("Agent entrance: a connection ended: %s", type(error).__name__)
        except Exception:
            # a stranger could write it as often as they like
            logger.log(logging.ERROR if place.agent else logging.DEBUG, "Agent entrance: a request failed", exc_info=True)
        finally:
            self.places.leave(place)
            self.shutdown_request(sock)


# ---- the listener ------------------------------------------------------------------------------------------------------------------

class Entrance:
    def __init__(self, sockets, port, key):
        """``key``: what has the ``fingerprint`` of AnnZarro's key, a :class:`.entrance_key.Door` where this process serves."""
        self.port, self._key = port, key
        self._sockets, self._places = sockets, None
        self._servers, self.closed = [], False
        self.addresses = [sock.getsockname()[0] for sock in sockets]

    @property
    def fingerprint(self):
        """Of the key now: it can change while this serves."""
        return self._key.fingerprint

    def local_url(self):
        """The address for programs on this computer. None only where the computer has no loopback address: ``local/*`` answers nobody else."""
        address = listeners.literal_for({"addresses": self.addresses})
        return address and f"https://{listeners.shown(address, self.port)}"

    def line(self) -> str:
        address = listeners.literal_for({"addresses": self.addresses}) or self.addresses[0]
        return f"Agents connect to https://{listeners.shown(address, self.port)}  key {self.fingerprint}"

    def start(self, app) -> None:
        self._places, filtered = _Places(), _filter(app, app.config.get("auth_enabled", False))
        self._servers = [_Server(sock, filtered, self._key, self._places, partial(_agent_of, app.config), app.config) for sock in self._sockets]
        for server in self._servers:
            threading.Thread(target=server.serve_forever, daemon=True, name="agent-entrance").start()

    def close(self) -> None:
        self.closed = True                  # a question held for the user is answered now
        for sock in self._sockets:
            sock.close()
        for server in self._servers:
            server.shutdown()               # returns when its loop has ended; the loop's thread closes the socket only after that
            server.server_close()           # so that the port is free when this returns
        self._servers = []

    def finish(self, until) -> None:
        """After :meth:`close`: wait for the connections there are, each for its own time and all of them up to ``until`` (monotonic)."""
        while self._places and self._places.any() and time.monotonic() < until:
            self._places.end_late()
            time.sleep(0.05)


def prepare(app, config, instance):
    """Make or load the key and take the port; returns the problem that keeps agents off, or None. Every process that serves calls this:
    ``identity.prepare`` also makes a certificate again that is gone, which ``identity.read`` does not look at."""
    try:
        found = identity.prepare(config, instance)
    except identity.IdentityError as error:
        return error.problem
    try:
        door = entrance_key.Door(config, instance)
        door.context()
    except identity.IdentityError as error:
        return error.problem
    except (OSError, ValueError) as error:
        logger.warning("Agents: OpenSSL does not take the key in %s: %s", found.key_file.parent, error)
        return owner.Problem(f"AnnZarro cannot use its key in {found.key_file.parent}", advice="AnnZarro's log says why")
    if listeners.handed_over:
        sockets, problem = listeners.handed_over
        sockets = [sock.dup() for sock in sockets]
    else:
        sockets, problem = _open(config)
    if problem:
        return problem
    app.extensions[EXTENSION] = Entrance(sockets, sockets[0].getsockname()[1], door)
    return None


def open_for_workers(config, instance):
    """``(sockets, problem, line)`` for a process that serves nothing itself: its children call :func:`prepare`. The key is made here, once."""
    try:
        found = identity.prepare(config, instance, start=os.getpid())         # its children are told apart from another start by it
    except identity.IdentityError as error:
        return [], error.problem, None
    sockets, problem = _open(config)
    if problem:
        return [], problem, None
    return sockets, None, Entrance(sockets, sockets[0].getsockname()[1], found).line()


def _open(config):
    """:func:`_listen`, and the port is remembered."""
    sockets, problem = _listen(config)
    if problem:
        return None, problem
    port = sockets[0].getsockname()[1]
    folder = admin.state_dir(config, create=True)
    last = listeners.last_port(folder, LAST_PORT_FILE)
    if last not in (None, port):
        logger.warning("The port for agents was %d at the last start and is %d now. Agents that connect by its address need the new one.", last, port)
    listeners.keep_port(folder, LAST_PORT_FILE, port)       # beside the page's
    return sockets, None


def _listen(config):
    """``(sockets, None)``: every address the page's side holds and both loopback ones, on one port; or ``(None, problem)``. Programs on this
    computer come by a loopback address, whatever ``--host`` names."""
    declared = config.get(listeners.KEY)
    page = int(declared["port"] if declared else config.get("port") or 8000)
    chosen = settings.setting(config, "agent.port")
    if chosen == page:
        return None, owner.Problem(f"the agent port {page} is the page's own port (`agent.port`)", advice="Set `agent.port` to another one")
    if chosen:
        ports = [chosen]
    else:
        last = listeners.last_port(admin.state_dir(config), LAST_PORT_FILE)       # agents kept that address
        after = [0] * PORTS_TRIED if reach.desktop() else range(page + 1, min(page + PORTS_TRIED, 65535) + 1)
        ports = [port for port in (last, *after) if port is not None and port != page]
    failure = None
    try:
        addresses = listeners.and_loopbacks(declared["addresses"] if declared else listeners.named(config.get("host") or "127.0.0.1"))
        for port in ports:
            try:
                return listeners.hold_all(addresses, port), None
            except OSError as error:
                failure = error
    except (OSError, UnicodeError) as error:            # a host that is no name: the page's side says so
        failure = error
    logger.warning("Agents: no port for agents: %s", failure)
    if chosen and getattr(failure, "errno", None) == errno.EADDRINUSE:
        return None, owner.Problem(f"the agent port {chosen} is in use (`agent.port`)")
    if chosen:
        return None, owner.Problem(f"the agent port {chosen} cannot be opened (`agent.port`)", advice="AnnZarro's log says why")
    return None, owner.Problem("AnnZarro found no free port for agents", advice="Set `agent.port` to one")
