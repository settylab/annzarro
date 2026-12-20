"""The connections of the signed way (``annzarro/agent/signed.py``): one for each request, to the page's own address.

A site's certificate and name are verified as for every other address (``transport.make_context``). What comes back is handed on as it came;
the caller believes only what AnnZarro signed."""
from __future__ import annotations

import http.client
import zlib

from annzarro.agent import signed
from annzarro.agent.wait import REPLY_TIMEOUT_S

from . import transport

MAX_ANSWER = 16 * 1024 * 1024


def sender(url, proxy=None, ca_file=None, env=None):
    """``send`` for :class:`signed.SignedWay`. Raises ``signed.NotSent`` (its ``__cause__`` is the step that failed, with a sentence) where no
    connection was made. It sends the headers it is given and those that delimit the body, and follows no redirect."""
    target = transport.parse_url(url)
    through = transport.parse_proxy(proxy) if proxy else transport.proxy_from_environment(target, env)

    def send(method, path, headers, body):
        try:
            sock = transport.connect_socket(target, through)
            if target.scheme == "https":
                sock = transport.wrap_tls(sock, target, ca_file, None)
        except transport.StepError as error:
            raise signed.NotSent() from error
        kind = http.client.HTTPSConnection if target.scheme == "https" else http.client.HTTPConnection
        connection = kind(target.host, target.port)
        connection.sock = sock
        try:
            sock.settimeout(REPLY_TIMEOUT_S)
            connection.putrequest(method, target.prefix + path, skip_accept_encoding=True)
            for name, value in headers.items():
                connection.putheader(name, value)
            if body is not None or method == "POST":
                connection.putheader("Content-Length", str(len(body or b"")))
            connection.endheaders(body)
            reply = connection.getresponse()
            return signed.Raw(reply.status, reply.getheaders(), _whole(reply))
        finally:
            connection.close()
    return send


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
