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
import json
import os
import re
import sys
from urllib.parse import quote

from flask import current_app, g, has_request_context

TEXT_TYPES = ("application/json", "text/")
#: Hint keys of a stored panel set (the server that saved it): never given to, or taken from, a restricted user.
HINT_KEYS = ("datasetAbs",)


#: A path starts where the character before it is not part of a name: ``/d`` is not the end of ``/xx/d``. The letter of an
#: escape (``\n``) and the digits of a percent-encoded character are not part of a name.
_BEHIND = r"(?:(?<![\w.~\-])|(?<=(?<!\\)\\[bfnrt])|(?<=(?<!\\)\\\\\\[bfnrt])|(?<=%[0-9A-Fa-f]{2}))"
#: A path ends where no name goes on: ``/d`` is not the start of ``/data``, ``/d.bak`` or ``/d-2``. Percent-encoded letters
#: beyond ASCII go on (``%C3%BC``), the punctuation among them (``%E2%80%94``, a dash) does not.
_AFTER = r"(?![\w~\-]|\.\w|%(?!E2%80)[89A-Fa-f][0-9A-Fa-f])"
_LITERAL = re.compile(r'"[^"\\]*(?:\\.[^"\\]*)*"')


def _forms(path):
    """``path`` as it can appear in a reply: raw, JSON-escaped (``\\uXXXX`` for non-ASCII, doubled backslashes), and
    with forward slashes (a Windows path some route normalised), each also JSON-escaped."""
    path = path.rstrip("/\\") or path
    spellings = {path, path.replace("\\", "/")}
    # the percent-encoded spellings: of a URL's path, and of a value in its query
    spellings |= {quote(text, safe=safe) for text in spellings for safe in ("/", "")}
    return {form for text in spellings for form in (text, json.dumps(text)[1:-1], json.dumps(text, ensure_ascii=False)[1:-1])}


def _separators(form):
    """The separators that go with the cut spelling ``form``. A backslash is one where ``form`` is a Windows path as it is
    (never before a quote) or where it is doubled; any other may begin an escape (``\\"``, ``\\n``), and the text needs it."""
    plain_windows = "\\" in re.sub(r"\\u[0-9a-f]{4}|\\\\", "", form)
    return r"(?:/|%2F|%5C|" + (r'\\(?!")' if plain_windows else r'\\\\|\\(?![\"\\/bfnrtu])') + ")*"


def _flat(text):
    """``text`` with every run of backslashes as one, and none before a slash: however deep a path is escaped, it reads the same."""
    # one pass that takes the slash along
    return re.sub(r"\\+(/?)", lambda run: run.group(1) or "\\", text) if "\\" in text else text


def _parts(path):
    return [p for p in re.split(r"[\\/]+", path) if p]


def anchors(grants):
    """``{real path of a grant: number of parent folders its display name keeps}``.

    A grant is shown by its own name (``pub``); two grants with the same name in different places would then be
    one name, so each of them keeps as many parent names as it takes to tell them apart (``a/pub``, ``b/pub``).
    """
    reals = sorted({g["real"].rstrip(os.sep) for g in grants})
    by_name = {}
    for real in reals:
        by_name.setdefault(os.path.basename(real), []).append(real)
    kept = {real: 0 for real in reals}
    for group in by_name.values():
        if len(group) < 2:
            continue
        depth = 0
        while depth < max(len(_parts(r)) for r in group):
            depth += 1
            tails = [tuple(_parts(r)[-(depth + 1):]) for r in group]
            if len(set(tails)) == len(tails):
                break
        for real in group:
            kept[real] = min(depth, len(_parts(real)) - 1)
    return kept


def above(real, kept):
    """The part of ``real`` that a display name leaves out: everything but the last ``kept + 1`` names."""
    names = real.rstrip(os.sep).split(os.sep)
    return os.sep.join(names[:len(names) - (kept + 1)])


def _grant_rules(user):
    """``(a spelling of the part above a grant, the regex that cuts it from an absolute path under the grant)``
    (``/srv/d/pub/p1.zarr`` to ``pub/p1.zarr``)."""
    from . import access
    active = access.grants_of(user).active()
    kept = anchors(active)
    rules = []
    for real in kept:
        lead_text = above(real, kept[real])
        name = real[len(lead_text):].lstrip(os.sep)
        if not lead_text.strip(os.sep) or not name:
            continue
        names = "|".join(re.escape(n) for n in sorted(_forms(name), key=len, reverse=True))
        for lead in _forms(lead_text) | _forms(os.path.realpath(lead_text)):
            # the separator, then the grant's own name: the part above the grant is what goes
            rules.append((lead, re.compile(_BEHIND + re.escape(lead) + r"(?:[\\/]|%2F|%5C)+(?=(?:" + names + ")" + _AFTER + ")")))
    return rules


def _roots():
    """What a reply may name for nobody but an admin: every data root, the configured data directory, home, and the
    places the server keeps its own files (state, panel sets, cache, the log's folder, the Python prefix)."""
    from . import confinement
    from annzarro.utils import paths
    config = current_app.config
    named = [config.get("state_dir"), config.get("panel_sets_dir"), config.get("cache_dir"), sys.prefix]
    log_file = config.get("log_file")
    named.append(os.path.dirname(os.path.abspath(os.path.expanduser(str(log_file)))) if log_file else None)
    for fallback in (paths.user_state_dir, paths.panel_sets_dir, paths.cache_dir, lambda: os.path.dirname(paths.default_log_file())):
        try:
            named.append(str(fallback()))
        except Exception:                       # a default that cannot be worked out names nothing
            pass
    found = set()
    for root in confinement.allowed_roots(config) + [config.get("data_dir") or "", os.path.expanduser("~")] + named:
        if root:
            expanded = os.path.expanduser(str(root))
            found.update({expanded, os.path.abspath(expanded), os.path.realpath(expanded)})
    return sorted((r.rstrip("/\\") for r in found if r.strip("/\\")), key=len, reverse=True)


def _rules(user):
    """``(probes, rules)``: the spellings to cut for ``user``, each with its regex, and the shortest flat texts (:func:`_flat`)
    of which a text must hold one before any rule can match."""
    rules = list(_grant_rules(user))
    for root in _roots():
        rules += [(form, re.compile(_BEHIND + re.escape(form) + _AFTER + _separators(form))) for form in _forms(root)]
    probes = []
    for flat in sorted({_flat(form) for form, _ in rules}, key=len):
        if not any(known in flat for known in probes):
            probes.append(flat)
    return probes, rules


def _is_json(text):
    if text.lstrip()[:1] not in ("{", "[", '"'):
        return False
    try:
        json.loads(text, parse_int=str, parse_float=str)        # only whether it is JSON: no limit on a number's digits
    except (ValueError, RecursionError):
        return False
    return True


def _hide(text, probes, rules):
    flat = _flat(text)
    if not any(probe in flat for probe in probes):
        return text
    if _is_json(text):
        # one string at a time, as its reader gets it: what is cut can then not take a part of an escape, and JSON inside a
        # string (a panel set sent as text) is cut the same way. A string without a path keeps its bytes.
        def literal(match):
            found = match.group()
            if "/" not in found and "\\" not in found and "%" not in found:
                return found
            value = json.loads(found) if "\\" in found else found[1:-1]
            cut = _hide(value, probes, rules)
            if cut == value:
                return found
            made = json.dumps(cut, ensure_ascii=found.isascii())
            return re.sub("[\ud800-\udfff]", lambda half: f"\\u{ord(half.group()):04x}", made)
        return _LITERAL.sub(literal, text)
    for form, rule in rules:
        if form in text:
            text = rule.sub("", text)
    return text


def hide(text, user):
    """``text`` as ``user`` (a restricted user) may be shown it. JSON stays JSON."""
    return _hide(text, *_rules(user))


def shown(path):
    """``path`` as the current requester is shown it (itself for anyone not restricted)."""
    from . import access
    user = access.restricted_user() if has_request_context() else None
    return hide(path, user) if user and isinstance(path, str) else path


def candidates(user, value):
    """Every absolute path a restricted user's display spelling ``value`` may name, in the order :func:`resolve` looks.

    One grant can hold below it what another is shown as: a folder ``a`` with ``pub`` in it, and a second folder ``pub`` that
    is shown as ``a/pub`` to tell it from a third. Whether a path exists is not looked at.
    """
    from . import access
    cleaned = os.path.normpath(value)
    if os.path.isabs(cleaned) or cleaned.startswith(".."):
        return []
    names = cleaned.split(os.sep)
    found = []
    for real, depth in anchors(access.grants_of(user).active()).items():
        if names[:depth + 1] == real.split(os.sep)[-(depth + 1):]:
            candidate = os.path.join(above(real, depth), cleaned)
            if candidate == real or candidate.startswith(real + os.sep):
                found.append(candidate)
    return found


def resolve(user, value):
    """The absolute path a restricted user's display spelling ``value`` names (the first of :func:`candidates`), or None.

    ``value`` is relative and starts with the display name of a granted folder or store (what
    :func:`access.display_path` makes: the grant's own name, with parent names where two grants share one).
    """
    return next(iter(candidates(user, value)), None)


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


def _spelled_by_client():
    """The absolute paths the current request itself carries (query, form, JSON body), longest first."""
    from flask import request
    values = list(request.args.values()) + list(request.form.values())
    body = request.get_json(silent=True)
    if isinstance(body, dict):
        values += [v for v in body.values() if isinstance(v, str)]
    roots = set(_roots())
    # a spelling that is itself one of the server's roots is never kept: a reply that kept a right guess and cut a wrong one
    # would tell which guess is a root
    return sorted({v for v in values if isinstance(v, str) and re.search(r"[\\/]", v) and os.path.isabs(v)
                   and v.rstrip("/\\") not in roots}, key=len, reverse=True)


def _hide_reply(response):
    from . import access
    if (response.direct_passthrough or response.is_streamed or "Content-Encoding" in response.headers
            or not response.mimetype or not response.mimetype.startswith(TEXT_TYPES)):
        return response
    user = access.restricted_user()
    if user is None:
        return response
    body = response.get_data(as_text=True)
    # An error reply gives the client's own spelling back as it was written (a path outside every root, one inside
    # an ungranted root and a missing one then read alike); cutting it would show how far up a root lies.
    kept = _spelled_by_client() if response.status_code >= 400 else []
    marks = {}
    for number, value in enumerate(kept):
        for form in sorted(_forms(value), key=len, reverse=True):
            # only the whole path: a spelling that is a prefix of, or inside, a longer path (``/``, ``/srv``) masks nothing
            # of it, or hide() would miss the root and the restore would hand it back
            whole = re.compile(r"(?<![\w.~\-/%])" + re.escape(form) + r"(?![\w.~\-/%\\])")
            if whole.search(body):
                mark = f"\ue000{number}\ue001"
                marks[mark] = form
                body = whole.sub(lambda _m, mark=mark: mark, body)
    shown_body = hide(body, user)
    for mark, form in marks.items():
        shown_body = shown_body.replace(mark, form)
    body = response.get_data(as_text=True)
    if shown_body != body:
        response.set_data(shown_body)
    return response


def install(app):
    """Register the reply hook. Call after ``http_cache.install_gzip`` so it runs before the compression."""
    app.after_request(_hide_reply)
    # a reply written a chunk at a time (core/array_response.stream_names) names the path through this
    app.extensions["path_shown"] = shown
