"""Tell the data routes when the browser has gone, and answer the work they abandon.

``core/cancel.py`` holds the probe and the checkpoints; this module builds the probe of one request
from what the server under it offers, and nothing else:

* waitress: ``environ['waitress.client_disconnected']``. waitress only notices a close while it
  reads the channel, which with its default ``channel_request_lookahead`` of 0 it does not do
  during a request, so ``server.py`` serves with a lookahead of 1 (and not when the switch is off).
* gunicorn (gthread) and werkzeug's development server: the client socket in
  ``environ['gunicorn.socket']`` / ``environ['werkzeug.socket']``, asked with a non-blocking
  ``MSG_PEEK``. Only an orderly close (``b''``) or a reset is "gone". Readable bytes are a pipelined
  request from a client that is still there; no data is "alive"; a TLS socket cannot peek, so it is
  never probed. A probe that cannot tell leaves the request unprobed: no false cancellation.

Only ``GET`` requests under ``/api/<version>/data/``, a dataset's ``info`` and its ``uns`` routes are probed, and the waits of
``POST /mcp`` (``wait_for_render``, ``wait_for_decision``), which free their slot and share nothing. Everything else keeps today's
behaviour, so no work shared between requests (computed streams, caches) can be abandoned under
another request that waits for it.

``server.abandon_on_disconnect: false`` is the kill switch: no probe, the old behaviour.
"""

import logging
import re
import select
import socket

from annzarro.core import cancel

logger = logging.getLogger(__name__)

#: nginx's "client closed request"; the browser never sees it
STATUS_CLIENT_CLOSED = 499

# The data routes, and the per-request GET reads beside them: a dataset's info and its uns (structure and values).
# Their work belongs to the one request; nothing is shared or cached under another request's wait.
_DATA_PATH = re.compile(r"/api/v\d+/(?:data/|datasets/[^?]+/info$|datasets/(?:[^?]+/)?uns(?:/|$))")
_PEEK = socket.MSG_PEEK | getattr(socket, "MSG_DONTWAIT", 0)


def enabled(config) -> bool:
    return bool(config.get("abandon_on_disconnect", True))


def socket_probe(sock):
    """A probe for the client socket ``sock``: True only when the peer has closed (or reset) the connection."""
    def ask() -> bool:
        try:
            if not select.select([sock], [], [], 0)[0]:
                return False
            return sock.recv(1, _PEEK) == b""
        except (ConnectionError, ConnectionResetError):
            return True
        except (BlockingIOError, ValueError, OSError):
            # nothing to read, a TLS socket (no flags), a closed descriptor: cannot tell, so not gone
            return False
    return ask


def probe_of(environ):
    """The probe the server under this request offers, or None."""
    ask = environ.get("waitress.client_disconnected")
    if callable(ask):
        return ask
    sock = environ.get("gunicorn.socket") or environ.get("werkzeug.socket")
    return socket_probe(sock) if sock is not None else None


def install(app) -> None:
    """Probe the data requests of ``app`` and answer an abandoned one with an empty 499."""
    from flask import request

    if not enabled(app.config):
        logger.info("abandon_on_disconnect is off: reads run to the end after the client has gone")
        return

    @app.before_request
    def _probe_the_client():
        # on every request, either way: gthread and waitress workers reuse their threads
        cancel.set_probe(None)
        if request.method == "GET" and _DATA_PATH.search(request.path):
            ask = probe_of(request.environ)
            if ask is not None:
                cancel.set_probe(ask)
                # a request that waited in the thread queue while its client left is not started
                cancel.checkpoint("start")

    @app.teardown_request
    def _forget_the_client(_exc):
        cancel.set_probe(None)

    inner = app.wsgi_app

    def answer_abandoned(environ, start_response):
        try:
            return inner(environ, start_response)
        except cancel.ClientGone as gone:
            logger.debug("client gone before the reply (%s)", gone.stage)
            start_response("499 Client Closed Request", [("Content-Length", "0")])
            return [b""]

    app.wsgi_app = answer_abandoned
