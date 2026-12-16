"""The ``static`` view: files under a build token, cache headers by token, and compression.

``/static/v-<token>/<file>`` is served as ``/static/<file>`` when the token is
this process's current build (``static_versions.build_id``), and is then
``Cache-Control: public, max-age=31536000, immutable``. Any other token is
refused with 410: a tab opened before an upgrade (or a request that reached an
older or newer host) never gets code under a token that is not this build's.
A URL without a token keeps the old behaviour (``no-cache``, ETag, 304).

Text files are compressed on first use and kept in memory, per process:
gzip level 6 with ``mtime=0`` (every worker makes the same bytes), brotli
quality 9 when ``brotli`` or ``brotlicffi`` is already importable. Switch:
``compress_responses``. A compressed variant ignores ``Range``.

The endpoint name stays ``static``, so the public access gate, the login
exemption and the metrics keep working.
"""
import gzip
import logging
import mimetypes
import os
import threading

from flask import current_app, make_response, request, send_from_directory
from werkzeug.exceptions import NotFound

from . import static_versions
from .http_cache import gzip_enabled

logger = logging.getLogger(__name__)

IMMUTABLE = "public, max-age=31536000, immutable"
COMPRESSIBLE = {".js", ".mjs", ".css", ".html", ".svg", ".json", ".map", ".txt", ".md"}
MIN_BYTES = 1024
WORTH_IT = 0.9

try:   # only if already importable: no dependency is added for it
    import brotli as _brotli
    _brotli_compress = lambda data: _brotli.compress(data, quality=9)
except ImportError:
    try:
        import brotlicffi as _brotli
        _brotli_compress = lambda data: _brotli.compress(data, quality=9)
    except ImportError:
        _brotli_compress = None

_cache = {}   # (path, encoding): (size, mtime_ns, bytes or None when not worth sending)
_lock = threading.Lock()
stats = {"compressed": 0}   # how many compressions were made (tests count them)


def _encoding_for(path, size):
    """``gzip``, ``br`` or None: what this request is answered with."""
    if (size < MIN_BYTES or os.path.splitext(path)[1].lower() not in COMPRESSIBLE
            or not gzip_enabled(current_app.config)):
        return None
    accepted = request.accept_encodings
    if _brotli_compress is not None and accepted.quality("br") > 0:
        return "br"
    return "gzip" if accepted.quality("gzip") > 0 else None


def _variant(path, encoding, st):
    """The compressed bytes of the file, from memory when its size and mtime still match; None if not worth it."""
    key = (path, encoding)
    with _lock:
        hit = _cache.get(key)
    if hit and hit[0] == st.st_size and hit[1] == st.st_mtime_ns:
        return hit[2]
    with open(path, "rb") as handle:
        raw = handle.read()
    data = gzip.compress(raw, compresslevel=6, mtime=0) if encoding == "gzip" else _brotli_compress(raw)
    if len(data) >= WORTH_IT * len(raw):
        data = None
    with _lock:
        _cache[key] = (st.st_size, st.st_mtime_ns, data)
        stats["compressed"] += 1
    return data


def _gone(token):
    response = make_response("This page was built from an older or newer release than the server runs. "
                             "Reload the page.\n", 410)
    response.headers["Content-Type"] = "text/plain; charset=utf-8"
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-AnnZarro-Build"] = static_versions.build_id()
    return response


def serve(filename):
    """The view function of the ``static`` endpoint."""
    folder = current_app.static_folder
    if not folder:
        raise NotFound()
    token, rel = static_versions.split_token(filename)
    current = static_versions.build_id()
    if token is not None and token != current:
        return _gone(token)
    full = os.path.join(folder, rel)
    response = send_from_directory(folder, rel)   # 404 for a missing file; 304 and Range for identity
    if token is not None and static_versions.immutable_mode():
        response.headers["Cache-Control"] = IMMUTABLE
    ext = os.path.splitext(rel)[1].lower()
    if ext not in COMPRESSIBLE:
        return response
    response.vary.add("Accept-Encoding")
    if response.status_code not in (200, 206):   # a Range request is answered whole when a variant applies
        return response
    try:
        st = os.stat(full)
        encoding = _encoding_for(full, st.st_size)
        data = _variant(full, encoding, st) if encoding else None
    except OSError:
        return response
    if data is None:
        return response
    etag = (response.get_etag()[0] or f"{st.st_mtime_ns:x}-{st.st_size:x}")
    compressed = make_response(data)
    compressed.headers["Content-Type"] = response.headers.get("Content-Type") or mimetypes.guess_type(rel)[0] or "application/octet-stream"
    compressed.headers["Content-Encoding"] = encoding
    compressed.headers["Cache-Control"] = response.headers["Cache-Control"]
    compressed.vary.add("Accept-Encoding")
    compressed.last_modified = response.last_modified
    compressed.set_etag(f"{etag}-{'gz' if encoding == 'gzip' else 'br'}")
    response.close()
    return compressed.make_conditional(request, accept_ranges=False)


def install(app):
    """Replace Flask's static view with ``serve`` (same endpoint, same URL rule)."""
    if "static" in app.view_functions:
        app.view_functions["static"] = serve
