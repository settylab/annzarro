"""The build token of the static files, and the URLs a page names them by.

Every static URL a page names is ``/static/v-<version>-<hash10>/<file>``: one
token for the whole tree, in the path. A file under the current token is
immutable, so the browser asks for it once and then never again (served by
``static_files.py``); an upgrade, or an edit in a source checkout, moves the
token and with it every URL.

* installed copy (wheel, container, desktop app): the hash covers the relative
  path and the bytes of every file, computed once per process. Two builds that
  share a version number (a ``.dev0`` wheel rebuilt from another commit) differ.
* source checkout: the hash covers relative path, size and ``mtime_ns``, and is
  recomputed when the last computation is more than a second old, so an edit
  shows in the next page without a restart.

``server.static_cache: revalidate`` is the way back: pages name today's URLs
(``?v=`` on classic assets, plain module URLs), nothing is immutable and no
import map is written. The build token itself (``X-AnnZarro-Build``, the page's
``annzarro-build`` meta) stays on in both settings.

An import map lets the plain names (``/static/js/config.js``) resolve to the
tokened files, so a test, an agent or the console that imports a module by its
plain name gets the one live instance and not a second, stateless copy.
"""
import base64
import hashlib
import json
import os
import re
import threading
import time

from flask import current_app, request, url_for

from annzarro.utils.paths import source_checkout_root

TOKEN_SEGMENT = re.compile(r"^v-([A-Za-z0-9._-]+)/(.*)$", re.S)
CHECKOUT_REUSE_S = 1.0
HASH_LENGTH = 10

_lock = threading.Lock()
_memo = {}   # static folder: (computed at (monotonic), hash)


def in_source_checkout() -> bool:
    return source_checkout_root() is not None


def _version() -> str:
    import annzarro
    return re.sub(r"[^A-Za-z0-9._]", "_", str(annzarro.__version__))


def _walk(folder):
    """``(relative path, absolute path)`` of every file under ``folder``, sorted."""
    found = []
    stack = [""]
    while stack:
        rel_dir = stack.pop()
        try:
            with os.scandir(os.path.join(folder, rel_dir)) as entries:
                for entry in entries:
                    rel = f"{rel_dir}{entry.name}"
                    if entry.is_dir(follow_symlinks=True):
                        stack.append(rel + "/")
                    elif entry.is_file(follow_symlinks=True):
                        found.append((rel, entry.path))
        except OSError:
            continue
    found.sort()
    return found


def tree_hash(folder: str, with_contents: bool) -> str:
    """First ten hex digits of a SHA-1 over the sorted tree: path and bytes, or path, size and mtime."""
    digest = hashlib.sha1()
    for rel, path in _walk(folder):
        digest.update(rel.encode("utf-8", "surrogateescape") + b"\0")
        try:
            if with_contents:
                with open(path, "rb") as handle:
                    for block in iter(lambda: handle.read(1 << 20), b""):
                        digest.update(block)
            else:
                st = os.stat(path)
                digest.update(f"{st.st_size}:{st.st_mtime_ns}".encode())
        except OSError:
            continue
        digest.update(b"\n")
    return digest.hexdigest()[:HASH_LENGTH]


def build_id(folder=None) -> str:
    """``<version>-<hash10>``: names this build of the code and its static files."""
    folder = folder or (current_app.static_folder or "")
    checkout = in_source_checkout()
    now = time.monotonic()
    with _lock:
        memo = _memo.get(folder)
        if memo and (not checkout or now - memo[0] < CHECKOUT_REUSE_S):
            return f"{_version()}-{memo[1]}"
    digest = tree_hash(folder, with_contents=not checkout)
    with _lock:
        _memo[folder] = (now, digest)
    return f"{_version()}-{digest}"


def split_token(filename: str):
    """``(token, file)`` of a ``v-<token>/<file>`` path, or ``(None, filename)``."""
    match = TOKEN_SEGMENT.match(filename or "")
    return (match.group(1), match.group(2)) if match else (None, filename)


def immutable_mode(config=None) -> bool:
    config = config if config is not None else current_app.config
    return str(config.get("static_cache", "immutable")).strip().lower() != "revalidate"


def token_for(path) -> str:
    """The ``?v=`` token of the revalidate setting: the version, plus the file's edit time in a checkout."""
    import annzarro
    token = annzarro.__version__
    if in_source_checkout():
        try:
            token += f".{os.stat(path).st_mtime_ns:x}"
        except OSError:
            pass
    return token


def static_url(filename: str, module: bool = False) -> str:
    """URL of a static file: under the build token, or today's form with ``static_cache: revalidate``.

    ``module`` marks an ES-module script, which stays a plain URL under ``revalidate`` (a module is
    identified by its URL, and a relative import carries no query)."""
    if immutable_mode():
        return url_for("static", filename=f"v-{build_id()}/{filename}")
    if module:
        return url_for("static", filename=filename)
    return url_for("static", filename=filename,
                   v=token_for(os.path.join(current_app.static_folder or "", filename)))


def import_map_text():
    """The text of the page's import map, or None when ``static_cache`` is ``revalidate``."""
    if not immutable_mode():
        return None
    base = request.script_root + (current_app.static_url_path or "/static") + "/"
    return json.dumps({"imports": {f"{base}js/": f"{base}v-{build_id()}/js/"}}, separators=(", ", ": "))


def csp_hash(text: str) -> str:
    """The CSP source for an inline script whose text is ``text``."""
    return "'sha256-" + base64.b64encode(hashlib.sha256(text.encode("utf-8")).digest()).decode() + "'"


def install(app) -> None:
    """Make the helpers available to every template."""
    app.jinja_env.globals["static_url"] = static_url
    app.jinja_env.globals["build_id"] = build_id
