"""The host to listen on when one of the addresses a host name stands for cannot exist on this machine."""
import errno
import os
import socket

#: what binding an address of a family this machine lacks answers
_NO_FAMILY = frozenset({errno.EADDRNOTAVAIL, errno.EAFNOSUPPORT, errno.EPROTONOSUPPORT})


def _try_bind(family, sockaddr):
    """Bind ``sockaddr`` once and let it go; raises ``OSError`` where that cannot be done."""
    with socket.socket(family, socket.SOCK_STREAM) as sock:
        if os.name != "nt":
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(sockaddr)


def servable(host):
    """``host``, or, where one of the addresses it names is of a family this machine lacks (``localhost`` with no ``::1``),
    the first one that can be bound: the server gives up the whole start for the one it cannot have. A host that can be
    served whole, or not at all, is returned as it is, so that the start fails and says why."""
    try:
        found = socket.getaddrinfo(host, 0, type=socket.SOCK_STREAM, flags=socket.AI_PASSIVE)
    except (OSError, UnicodeError):
        return host
    works, lacking = [], False
    for family, _, _, _, sockaddr in found:
        try:
            _try_bind(family, sockaddr)
            works.append(sockaddr[0])
        except OSError as error:
            if error.errno not in _NO_FAMILY:
                return host
            lacking = True
    return works[0] if lacking and works else host
