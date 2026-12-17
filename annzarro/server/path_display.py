"""
What a restricted user is shown of the server's paths
------------------------------------------------------

A restricted user may not learn where the data directory lies or what is above a grant (docs/deployment/
authentication.md). The listings already give them ``rel_path`` from the granted folder's name down
(:func:`access.display_path`); this module makes every other reply agree:

* **Out:** an ``after_request`` hook (:func:`install`) rewrites the absolute spelling of any granted path in a
  text or JSON reply of a restricted requester to its display spelling, so ``/srv/lab/data/pub/p1.zarr`` reaches
  the page as ``pub/p1.zarr``, whatever route made it (a listing, an echo of ``dataset_path``, an error text).
  What remains of the server's roots (the data directories, the account's home) is cut from the reply too: the
  safety net that makes a new route that names a root harmless. Binary and streamed replies are not touched (a
  stream is written by its route, which names the path as the client sent it).
* **In:** :func:`resolve` maps a display spelling back to the granted path, so the page can send what it was
  shown (``confinement.resolve_relative_dataset_paths``). A name inside the data directory still resolves
  there; a granted folder in another root resolves by its own name.
* **Stored sets:** :func:`scrub_panel_set` drops the hints (``datasetAbs``, ``view.store.abs``) from a set a
  restricted user writes or reads.

Unrestricted users and admins see paths as before: the documentation says panel sets and links name server
paths for them, and single-user and desktop servers have no one to hide them from.
"""
import os
import re

from flask import current_app, g, has_request_context

TEXT_TYPES = ("application/json", "text/")
#: Hint keys of a stored panel set (the server that saved it): never given to, or taken from, a restricted user.
HINT_KEYS = ("datasetAbs",)


#: A path starts where the character before it is not part of a name: ``/d`` is not the end of ``/xx/d``.
_BEHIND = r"(?<![\w.~\-])"
_AFTER = r"(?=[\\/\"'\s,\])}]|$)"


def _variants(path):
    """``path`` as written in a text and as written inside a JSON string (backslashes doubled)."""
    path = path.rstrip("/\\") or path
    return {path, path.replace("\\", "\\\\")} if "\\" in path else {path}


def _spellings(path):
    """The real path and the path as the server was configured with it (``/var`` and ``/private/var``)."""
    return {p for p in (path, os.path.abspath(path) if path else "") if p}


def _grant_rules(user):
    """``[(regex, replacement)]`` turning an absolute path under a grant into its display spelling."""
    from . import access
    rules = []
    for grant in access.grants_of(user).active():
        real = grant["real"].rstrip(os.sep)
        parent, base = os.path.dirname(real), os.path.basename(real)
        if not parent or not base:
            continue
        for lead in _variants(parent) | _variants(os.path.realpath(parent)):
            # the separator, then the grant's own name: the part above the grant is what goes
            rules.append(re.compile(_BEHIND + re.escape(lead) + r"[\\/]+(?=" + re.escape(base) + r"(?![^\\/\"'\s,\]}]))"))
    return rules


def _roots():
    """What a reply may name for nobody but an admin: every data root, the configured data directory, home."""
    from . import confinement
    config = current_app.config
    found = set()
    for root in confinement.allowed_roots(config) + [config.get("data_dir") or "", os.path.expanduser("~")]:
        if root:
            found.update(_spellings(os.path.expanduser(root)))
            found.add(os.path.realpath(os.path.expanduser(root)))
    return sorted((r.rstrip("/\\") for r in found if r.strip("/\\")), key=len, reverse=True)


def hide(text, user):
    """``text`` as ``user`` (a restricted user) may be shown it."""
    for rule in _grant_rules(user):
        text = rule.sub("", text)
    for root in _roots():
        for spelling in _variants(root):
            if spelling in text:
                text = re.sub(_BEHIND + re.escape(spelling) + _AFTER + r"[\\/]*", "", text)
    return text


def shown(path):
    """``path`` as the current requester is shown it (itself for anyone not restricted)."""
    from . import access
    user = access.restricted_user() if has_request_context() else None
    return hide(path, user) if user and isinstance(path, str) else path


def resolve(user, value):
    """The absolute path a restricted user's display spelling ``value`` names, or None.

    ``value`` is relative and starts with the name of a granted folder or store (what
    :func:`access.display_path` makes); the match is by that exact name.
    """
    from . import access
    cleaned = os.path.normpath(value)
    if os.path.isabs(cleaned) or cleaned.startswith(".."):
        return None
    first = cleaned.split(os.sep)[0]
    for grant in access.grants_of(user).active():
        real = grant["real"].rstrip(os.sep)
        if os.path.basename(real) == first:
            candidate = os.path.join(os.path.dirname(real), cleaned)
            if candidate == real or candidate.startswith(real + os.sep):
                return candidate
    return None


def scrub_panel_set(doc):
    """``doc`` (a stored panel set) without the absolute-path hints, for a restricted user. Returns ``doc``."""
    if not isinstance(doc, dict):
        return doc
    for key in HINT_KEYS:
        doc.pop(key, None)
    view = doc.get("view")
    store = view.get("store") if isinstance(view, dict) else None
    if isinstance(store, dict):
        store.pop("abs", None)
    return doc


def _hide_reply(response):
    from . import access
    if (response.direct_passthrough or response.is_streamed or "Content-Encoding" in response.headers
            or not response.mimetype or not response.mimetype.startswith(TEXT_TYPES)):
        return response
    user = access.restricted_user()
    if user is None:
        return response
    body = response.get_data(as_text=True)
    shown_body = hide(body, user)
    if shown_body != body:
        response.set_data(shown_body)
    return response


def install(app):
    """Register the reply hook. Call after ``http_cache.install_gzip`` so it runs before the compression."""
    app.after_request(_hide_reply)
    # a reply written a chunk at a time (core/array_response.stream_names) names the path through this
    app.extensions["path_shown"] = shown
