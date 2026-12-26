"""The connections of the signed way (``annzarro/agent/signed.py``): one for each request, to the page's own address.

A site's certificate and name are verified as for every other address (``transport.make_context``). What comes back is handed on as it came;
the caller believes only what AnnZarro signed."""
from __future__ import annotations

import http.client
import socket
import threading
import zlib

from annzarro.agent import signed, wire
from annzarro.agent.wait import REPLY_TIMEOUT_S

from . import transport

MAX_ANSWER = 16 * 1024 * 1024
HELLO_S = 10.0                      # chosen: the longest wait for the whole answer to a ``hello``, however slowly it comes


def passed_over(url, env=None) -> bool:
    """Whether the environment names a proxy that is not used for ``url``: for an http address only one the caller names is."""
    target = transport.parse_url(url)
    return target.scheme == "http" and transport.proxy_from_environment(target, env) is not None


def sender(url, proxy=None, ca_file=None, env=None):
    """``send`` for :class:`signed.SignedWay`. Raises ``signed.NotSent`` (its ``__cause__`` is the step that failed, with a sentence) where no
    connection was made. It sends the headers it is given and those that delimit the body, and follows no redirect. ``to``: the address that
    answered before (``Raw.peer``), in place of asking for the name again."""
    target = transport.parse_url(url)
    through = transport.parse_proxy(proxy) if proxy else transport.proxy_from_environment(target, env) if target.scheme == "https" else None

    def send(method, path, headers, body, to=None):
        try:
            sock = transport.connect_socket(target, through, to=to)
            peer = None if through else (sock.family, sock.type, sock.proto, "", sock.getpeername())
            if target.scheme == "https":
                sock = transport.wrap_tls(sock, target, ca_file)
        except (transport.StepError, OSError) as error:
            raise signed.NotSent() from error
        kind = http.client.HTTPSConnection if target.scheme == "https" else http.client.HTTPConnection
        connection = kind(target.host, target.port)
        connection.sock = sock
        end = _Limit(sock, HELLO_S) if path == wire.TEXT_PATH or path.startswith(f"{wire.HELLO_PATH}?challenge=") else None
        try:
            sock.settimeout(HELLO_S if end else REPLY_TIMEOUT_S)     # not left to `end` alone: on Windows it may wake no reader
            connection.putrequest(method, target.prefix + path, skip_accept_encoding=True)
            for name, value in headers.items():
                connection.putheader(name, value)
            if body is not None or method == "POST":
                connection.putheader("Content-Length", str(len(body or b"")))
            connection.endheaders(body)
            reply = connection.getresponse()
            whole = _whole(reply)
            if end and end.over:
                raise socket.timeout("the hello took too long")
            return signed.Raw(reply.status, reply.getheaders(), whole, peer)
        finally:
            if end:
                end.cancel()
            connection.close()
    return send


class _Limit(threading.Timer):
    """Ends the connection ``sock`` after ``seconds``, also while its far end sends a byte now and then."""

    def __init__(self, sock, seconds):
        super().__init__(seconds, self._end)
        self.sock, self.over, self.daemon = sock, False, True
        self.start()

    def _end(self):
        self.over = True
        try:
            socket.socket.shutdown(self.sock, socket.SHUT_RDWR)     # under TLS too: the reader sees the end
        except OSError:
            pass


def _whole(reply) -> bytes:
    """The body as its maker made it. A proxy may have packed it, although nobody asked for that."""
    data = reply.read(MAX_ANSWER + 1)
    if reply.length and len(data) <= MAX_ANSWER:            # ``read`` with a limit does not say that the rest never came
        raise http.client.IncompleteRead(data, reply.length)
    if (reply.getheader("Content-Encoding") or "").strip().lower() == "gzip":
        unpack = zlib.decompressobj(31)
        try:
            data = unpack.decompress(data, MAX_ANSWER + 1)
        except zlib.error:
            raise http.client.HTTPException("not gzip") from None
    if len(data) > MAX_ANSWER:
        raise http.client.HTTPException("too large")
    return data
