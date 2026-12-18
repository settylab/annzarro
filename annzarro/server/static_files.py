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
import stat
import threading

from flask import current_app, make_response, request, send_from_directory
from werkzeug.exceptions import NotFound
from werkzeug.security import safe_join
from werkzeug.utils import get_content_type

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
    if token is not None and token != static_versions.build_id():
        return _gone(token)
    cache_control = IMMUTABLE if token is not None and static_versions.immutable_mode() else None
    ext = os.path.splitext(rel)[1].lower()
    full = safe_join(folder, rel)
    encoding = data = None
    if ext in COMPRESSIBLE and full:
        try:
            st = os.stat(full)
            if stat.S_ISREG(st.st_mode):
                encoding = _encoding_for(full, st.st_size)
                data = _variant(full, encoding, st) if encoding else None
        except OSError:
            pass
    if data is not None:
        # a compressed variant: answered whole (Range is ignored), under an ETag of its own
        response = make_response(data)
        response.headers["Content-Type"] = get_content_type(mimetypes.guess_type(rel)[0] or "application/octet-stream", "utf-8")
        response.headers["Content-Encoding"] = encoding
        response.headers["Cache-Control"] = cache_control or "no-cache"
        response.vary.add("Accept-Encoding")
        response.last_modified = st.st_mtime
        response.set_etag(f"{st.st_mtime_ns:x}-{st.st_size:x}-{'gz' if encoding == 'gzip' else 'br'}")
        return response.make_conditional(request, accept_ranges=False)
    response = send_from_directory(folder, rel)   # 404 for a missing file; 304 and Range for the file as it is
    if cache_control:
        response.headers["Cache-Control"] = cache_control
    if ext in COMPRESSIBLE:
        response.vary.add("Accept-Encoding")
    return response


def install(app):
    """Replace Flask's static view with ``serve`` (same endpoint, same URL rule)."""
    if "static" in app.view_functions:
        app.view_functions["static"] = serve
