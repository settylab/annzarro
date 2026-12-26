"""The addresses the server holds, with agent connections on and no sign-in (M2-CONTRACT 3h item 3).

What keeps another account of the machine from standing between a program and the server is that nobody else can listen on the address
the program dials, and that holds only for an address this server's listener holds. So with agents on and login off the server listens
on **both loopback addresses of its port** besides what ``--host`` names, and says which addresses it holds (:data:`KEY` in the app's
configuration): the run file names one of them, as a literal. A loopback address another program already holds leaves agent features
off.
"""
from __future__ import annotations

import errno
import json
import logging
import os
import socket
import sys
from annzarro.utils import private_files

logger = logging.getLogger(__name__)

#: The configuration key the serving code declares its listeners under: ``{"addresses": [...], "port": P, "taken": [...]}``. Not a
#: setting: nothing in a configuration file can name it (the serving code writes it, and gunicorn's arbiter hands it to its workers).
KEY = "_listeners"
ENVIRONMENT = "ANNZARRO_INTERNAL_LISTENERS"
#: Not a setting either: set by a process that will serve the entrance for agents (agent/entrance.py) beside the page
SERVES_ENTRANCE = "_serves_entrance"
#: What gunicorn's master opened for the entrance before it forked, for its workers: ``(sockets, None)`` or ``([], problem)``; else None
handed_over = None
#: What the entrance puts into a request's environment: that it came there, and the client certificate (DER) or None
ENTRANCE = "annzarro.entrance"
PEER_CERT = "annzarro.peer_cert"
#: What the signed way puts there (agent/signed_way.py): what the agent's signature said
SIGNED = "annzarro.signed"
LOOPBACKS = ((socket.AF_INET, "127.0.0.1"), (socket.AF_INET6, "::1"))
WILDCARD = {socket.AF_INET: "0.0.0.0", socket.AF_INET6: "::"}
#: errors that mean "this machine has no such address", not "somebody holds it"
_NO_FAMILY = frozenset({errno.EADDRNOTAVAIL, errno.EAFNOSUPPORT, errno.EPROTONOSUPPORT})


def on_entrance(environ) -> bool:
    """Whether a request came to the entrance for agents. No header can say so: those are ``HTTP_...`` in ``environ``."""
    return environ.get(ENTRANCE) is True


def by_key(environ) -> bool:
    """Whether the request was taken in for the key of an agent: it came to the entrance, or it was built from a signed message. Neither has
    a browser behind it, nor a name or a token of the page's side."""
    return on_entrance(environ) or SIGNED in environ


def shown(address, port) -> str:
    return f"[{address}]:{port}" if ":" in address else f"{address}:{port}"


def _resolve(host, port):
    """``(family, sockaddr)`` of every address ``--host`` names, each once."""
    host = "0.0.0.0" if host in ("", "*") else host.strip("[]")
    found, seen = [], set()
    for family, _, _, _, sockaddr in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM, flags=socket.AI_PASSIVE):
        if family in WILDCARD and (family, sockaddr[0]) not in seen:
            seen.add((family, sockaddr[0]))
            found.append((family, sockaddr))
    return found


def bind_on_windows(sock, address):
    """Bind ``sock`` so that the port is this server's alone. For a port that is taken Windows has two answers."""
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
    try:
        sock.bind(address)
    except OSError as error:
        if error.errno not in (errno.EADDRINUSE, errno.EACCES):
            raise
        raise OSError(errno.EADDRINUSE, "Address already in use, or reserved by Windows") from error


def _listen(family, sockaddr):
    """A listening socket (listening at once: a bound socket that does not listen yet can still be joined)."""
    sock = socket.socket(family, socket.SOCK_STREAM)
    try:
        if family == socket.AF_INET6:
            sock.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            bind_on_windows(sock, sockaddr)
        else:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind(sockaddr)
        sock.listen(128)
    except BaseException:
        sock.close()
        raise
    return sock


def _wildcard_covers_loopback() -> bool:
    """On Linux, and on Windows with the option of :func:`bind_on_windows`, a wildcard listener keeps everyone else off the loopback address
    of its family, this program included; on macOS a more specific bind beside it may be allowed (to verify), so the loopback addresses
    are bound by themselves there."""
    return sys.platform.startswith("linux") or hasattr(socket, "SO_EXCLUSIVEADDRUSE")


def servable(host):
    """``host``, or, where one of the addresses it names is of a family this machine lacks (``localhost`` without ``::1``), the first one
    that can be listened on: waitress and werkzeug give up the whole start for the one they cannot have (L27). A host that can be
    served whole, or not at all, is returned as it is."""
    try:
        found = _resolve(host, 0)
    except (OSError, UnicodeError):     # a name that is no host name ("a..b"): the start fails and says so
        return host
    works, lacking = [], False
    for family, sockaddr in found:
        try:
            _listen(family, sockaddr).close()
            works.append(sockaddr[0])
        except OSError as error:
            if error.errno not in _NO_FAMILY:
                return host
            lacking = True
    return works[0] if lacking and works else host


def hold(host, port):
    """Listen on what ``host`` names and on both loopback addresses: ``(sockets, declaration)``. A failure to bind what ``host`` names
    raises ``OSError`` (the server cannot start, as before); a loopback address somebody else holds goes to ``taken``."""
    sockets, held, taken, missing = [], [], [], None
    try:
        for family, sockaddr in _resolve(host, port):
            if port:
                sockaddr = (sockaddr[0], port, *sockaddr[2:])
            try:
                sock = _listen(family, sockaddr)
            except OSError as error:
                if error.errno not in _NO_FAMILY:
                    raise
                missing = error            # a name such as localhost also gives an address this machine does not have
                continue
            sockets.append(sock)
            port = sock.getsockname()[1]
            held.append((family, sockaddr[0]))
        if not sockets:
            raise missing or OSError(errno.EADDRNOTAVAIL, f"No address to listen on for {host}")
        for family, address in LOOPBACKS:
            if (family, address) in held or (_wildcard_covers_loopback() and (family, WILDCARD[family]) in held):
                continue
            try:
                sockets.append(_listen(family, (address, port)))
                held.append((family, address))
            except OSError as error:
                if error.errno not in _NO_FAMILY:
                    taken.append(shown(address, port))
    except BaseException:
        for sock in sockets:
            sock.close()
        raise
    return sockets, {"addresses": [address for _, address in held], "port": port, "taken": taken}


def named(host) -> list:
    """The addresses ``host`` names."""
    return [sockaddr[0] for _, sockaddr in _resolve(str(host), 0)]


def and_loopbacks(addresses) -> list:
    """``addresses``, and each loopback address that none of them covers."""
    return [*addresses, *(address for family, address in LOOPBACKS
                          if address not in addresses and not (_wildcard_covers_loopback() and WILDCARD[family] in addresses))]


def hold_all(addresses, port) -> list:
    """Listening sockets on ``port`` of every one of ``addresses`` (0: a free one, the same for all). ``OSError`` where one cannot be had;
    an address of a family this machine lacks is left out, as in :func:`hold`."""
    sockets, missing = [], None
    try:
        for address in addresses:
            try:
                sock = _listen(socket.AF_INET6 if ":" in address else socket.AF_INET, (address, port))
            except OSError as error:
                if error.errno not in _NO_FAMILY:
                    raise
                missing = error
                continue
            sockets.append(sock)
            port = sock.getsockname()[1]
        if not sockets:
            raise missing or OSError(errno.EADDRNOTAVAIL, "No address to listen on")
    except BaseException:
        for sock in sockets:
            sock.close()
        raise
    return sockets


def with_loopbacks(host, port):
    """For a server that binds by itself (gunicorn): ``(bind list, taken)``. Each loopback address is tried now and left out when
    somebody holds it, which ``taken`` says."""
    main = [sockaddr[0] for _, sockaddr in _resolve(str(host or "127.0.0.1"), port)]
    bind, taken = [shown(address, port) for address in main], []
    dual = WILDCARD[socket.AF_INET6] in main and _dual_stack()
    for family, address in LOOPBACKS:
        if address in main or (_wildcard_covers_loopback() and (WILDCARD[family] in main or (dual and family == socket.AF_INET))):
            continue
        try:
            _listen(family, (address, port)).close()
        except OSError as error:
            if error.errno not in _NO_FAMILY:
                taken.append(shown(address, port))
            continue
        bind.append(shown(address, port))
    return bind, taken


def declaration(names, taken=()):
    """What such a server declares once it listens: ``names`` are its sockets' ``getsockname()``."""
    held = [name[0] for name in names]
    if WILDCARD[socket.AF_INET6] in held and _dual_stack():
        held.append(WILDCARD[socket.AF_INET])
    return {"addresses": held, "port": names[0][1] if names else 0, "taken": list(taken)}


def _dual_stack() -> bool:
    """Whether a ``[::]`` listener that does not say otherwise takes IPv4 as well (Linux: ``net.ipv6.bindv6only`` 0)."""
    try:
        with open("/proc/sys/net/ipv6/bindv6only", encoding="ascii") as handle:
            return handle.read().strip() == "0"
    except OSError:
        return False


def held_by_another(port, address="127.0.0.1") -> bool:
    """Whether somebody listens on ``address:port`` now."""
    try:
        _listen(socket.AF_INET6 if ":" in address else socket.AF_INET, (address, port)).close()
    except OSError as error:
        return error.errno == errno.EADDRINUSE
    return False


def literal_for(declared) -> str:
    """The loopback literal of a declaration that the run file and the opening address name, or None when it holds neither."""
    addresses = set(declared.get("addresses") or ())
    for address, wildcard in (("127.0.0.1", "0.0.0.0"), ("::1", "::")):
        if address in addresses or wildcard in addresses:
            return address
    return None


def from_environment():
    """The declaration a gunicorn arbiter left for its workers, or None."""
    try:
        found = json.loads(os.environ.get(ENVIRONMENT) or "null")
    except ValueError:
        return None
    return found if isinstance(found, dict) else None


PORT_SENTENCE = "Port {last}, used last time, is held by another program. AnnZarro is on {port}. A tunnel to {last} now leads to that program."


def last_port(directory, name):
    """The port :func:`keep_port` kept in the file ``name`` of ``directory``, or None."""
    try:
        with open(os.path.join(str(directory), name), encoding="ascii") as handle:
            port = int(handle.read().strip())
    except (OSError, ValueError):
        return None
    return port if 0 < port < 65536 else None


def keep_port(directory, name, port) -> None:
    path = os.path.join(str(directory), name)
    try:
        with private_files.open_private(path, "w", encoding="ascii") as handle:
            handle.write(str(port))
    except OSError as error:
        logger.warning("Could not remember the port in %s: %s", path, type(error).__name__)


def note_port(directory, port):
    """Remember the port of this start under ``directory``; return the sentence to say when the port used last time is another
    program's now, else None."""
    last = last_port(directory, "agent-last-port")
    keep_port(directory, "agent-last-port", port)
    if last is not None and last != port and held_by_another(last):
        return PORT_SENTENCE.format(last=last, port=port)
    return None
