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
  stream is written by its route, which names the path as the client sent it). In an error, a text that holds a full
  path of any kind is replaced as a whole (:func:`_error_shown`).
* **In:** :func:`resolve` maps a display spelling back to the granted path, so the page can send what it was
  shown (``confinement.resolve_relative_dataset_paths``). A name inside the data directory still resolves
  there; a granted folder in another root resolves by its own name.
* **Stored sets:** :func:`scrub_panel_set` drops the hints (``datasetAbs``, ``view.store.abs``) from a set a
  restricted user writes or reads.
* **The reader's own text:** what the requester wrote comes back as they wrote it. The route that knows who wrote a text
  marks it: :func:`own` for what this request sent, :func:`set_shown` for a stored set (its ``texts_by``, written by the
  server only). A mark stands for the text in that one place. The reply is cut as a whole, the marks with it, and the
  texts are put in after that: a path the server adds to the same reply is still cut, also where it equals such a text.

Unrestricted users and admins see paths as before: the documentation says panel sets and links name server
paths for them, and single-user and desktop servers have no one to hide them from.
"""
import json
import os
import re
import secrets
import sys
from urllib.parse import quote

from flask import current_app, g, has_request_context

TEXT_TYPES = ("application/json", "text/")
#: Hint keys of a stored panel set (the server that saved it): never given to, or taken from, a restricted user.
HINT_KEYS = ("datasetAbs",)
#: What stands in an error reply to a restricted user in place of a text that holds a full path.
FULL_PATH_TEXT = "This text is left out because it may hold a full path. Use the names AnnZarro shows."


#: A path starts where the character before it is not part of a name: ``/d`` is not the end of ``/xx/d``. The letter of an
#: escape (``\n``) and the digits of a percent-encoded character are not part of a name.
#: ``https://host`` is an address: its host is not the start of a path.
def _starts(slash=""):
    """The regex for the place where a path starts; with ``slash``, for the place just after the slash it starts with."""
    address = "".join(f"(?<!{scheme}:/{slash})" for scheme in ("http", "https", "s3", "gs", "gcs"))
    return address + (rf"(?:(?<![\w.~\-]{slash})"
                      rf"|(?<=(?<!\\)\\[bfnrt]{slash})|(?<=(?<!\\)\\\\\\[bfnrt]{slash})|(?<=%[0-9A-Fa-f]{{2}}{slash}))")


_BEHIND = _starts()
#: A path ends where no name goes on: ``/d`` is not the start of ``/data``, ``/d.bak`` or ``/d-2``. Percent-encoded letters
#: beyond ASCII go on (``%C3%BC``), the punctuation among them (``%E2%80%94``, a dash) does not.
_AFTER = r"(?![\w~\-]|\.\w|%(?!E2%80)[89A-Fa-f][0-9A-Fa-f])"
#: Any full path: a slash where a path starts, then a name (``+/-`` is none). Whatever :func:`hide` cuts begins with one.
_FULL_PATH = re.compile("/" + _starts("/") + r"(?:[\w.~%]|-\w)")
_FULL_PATH_ENCODED = re.compile(r"(?i:%2F|\\u002f)[\w.~%\-]")
#: The same for a Windows path: a drive letter (``C:\\``) or a share (``\\\\host\\``), as it is or percent-encoded.
_FULL_PATH_WINDOWS = re.compile(r"(?:(?<!\w)|(?<=\\[bfnrt])|(?<=%[0-9A-Fa-f]{2}))[A-Za-z](?::|%3[Aa])(?:\\|%5[Cc])"
                                r"|(?:\\|%5[Cc]){2}[\w.~%$?\-]")
_NOT_FOUND = re.compile(r'"reason":\s*"not_found"')
_ESCAPED = re.compile(r"\\u([0-9A-Fa-f]{4})")
_TAG = re.compile(r"<[^<>]*>")
_LITERAL = re.compile(r'"[^"\\]*(?:\\.[^"\\]*)*"')


def _forms(path):
    """``path`` as it can appear in a reply: raw, JSON-escaped (``\\uXXXX`` for non-ASCII, doubled backslashes), and
    with forward slashes (a Windows path some route normalised), each also JSON-escaped."""
    path = path.rstrip("/\\") or path
    spellings = {path, path.replace("\\", "/")}
    # the percent-encoded spellings: of a URL's path, and of a value in its query
    spellings |= {quote(text, safe=safe) for text in spellings for safe in ("/", "")}
    return {form for text in spellings for form in (text, json.dumps(text)[1:-1], json.dumps(text, ensure_ascii=False)[1:-1])}


def folds():
    """Whether paths follow the rules of Windows: a name is the same in either case, and ``/`` separates as ``\\`` does."""
    return os.sep == "\\"


_ANY = r"(?:[\\/]|%2F|%5C)"
#: the first of a run of separators: a run is read once, not again from each of its own
_FIRST = r"(?<![\\/])(?<!%2F)(?<!%5C)" + _ANY


def spelled(path, encoded=True):
    r"""The regex for the Windows path ``path`` (or a part of one) in every spelling: any run of separators, the long form (``\\?\``), and with
    ``encoded`` the forms of :func:`_forms`. Either case too, by the flag ``re.IGNORECASE`` of who compiles it."""
    path = re.sub("^//[?.]/(UNC/)?", lambda long: "//" if long[1] else "", path.replace("\\", "/"), flags=re.IGNORECASE)
    long = f"{_FIRST}{_ANY}*(?:[?.]|%3F){_ANY}+"
    start = f"(?:{long}UNC{_ANY}+|{_FIRST}{_ANY}+)" if path.startswith("//") else f"(?:{long})?"
    names = path.strip("/")
    forms = sorted(_forms(names) if encoded else {names}, key=len, reverse=True)
    return start + "(?:" + "|".join(f"{_ANY}+".join(map(re.escape, re.split("/+|%2F", form))) for form in forms) + ")"


def _windows_rules(leads, roots):
    """The rules of :func:`_grant_rules` for ``leads`` (``(the part above a grant, the grant's name)``) and of :func:`_rules` for ``roots``; a
    whole drive is one only where a separator follows (``c: 3`` is none). The text of a rule is its longest name, in small letters: a text without it
    holds none of the path's spellings. A letter written as an escape (``\\u00fc``) has another one for its capital, so each case has its own."""
    rules = [(lead, _BEHIND + spelled(lead) + f"{_ANY}+(?=" + spelled(name) + _AFTER + ")") for lead, name in leads]
    rules += [(root, _BEHIND + spelled(root) + (_AFTER if _parts(root)[1:] else f"(?={_ANY})") + _separators("\\")) for root in roots]
    found = []
    for path, rule in rules:
        made, name = re.compile(rule, re.IGNORECASE), max(_parts(path), key=len)
        found += [(text, made) for text in sorted({form.casefold() for case in (name, name.lower(), name.upper()) for form in _forms(case)})]
    return found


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
    return _told_apart(kept)


def anchors_of(grants):
    """:func:`anchors` of a user's ``access.Grants``, worked out once for each such object (it never changes once it is made)."""
    known = grants.__dict__.get("_anchors")
    if known is None:
        known = grants._anchors = anchors(grants.active())
    return known


def _told_apart(kept):
    """``kept`` with more parent names where one grant's display name also fits a folder below another grant.

    A folder ``a`` that may hold ``pub``, and a second folder ``pub`` shown as ``a/pub`` to tell it from a third: ``a/pub/d.zarr``
    would name a dataset of either. Both get a longer name, so a name kept from before opens neither rather than the other one.
    A grant inside another one is no such case: both spellings name the same folder.
    """
    parts = {real: tuple(_parts(real)) for real in kept}
    while True:
        shown_as = {}
        for real, depth in kept.items():
            shown_as.setdefault(parts[real][-(depth + 1):], []).append(real)
        longer = set()
        for real, depth in kept.items():
            name = parts[real][-(depth + 1):]
            for length in range(1, len(name) + 1):
                for other in shown_as.get(name[:length], ()):
                    if other != real and parts[other] + name[length:] != parts[real]:
                        longer |= {real, other}
        # a name of every part is the path itself, which names one folder: there is nothing to add to it, and no need to
        longer = {real for real in longer if kept[real] < len(parts[real]) - 1}
        if not longer:
            return kept
        for real in longer:
            kept[real] += 1


def above(real, kept):
    """The part of ``real`` that a display name leaves out: everything but the last ``kept + 1`` names."""
    names = real.rstrip(os.sep).split(os.sep)
    return os.sep.join(names[:len(names) - (kept + 1)])


def _whole_names(name):
    """``(a spelling of "/" + name, the part of it that is the name)``."""
    return {(slash + form, form) for form in _forms(name) for slash in ("/", "%2F")}


def _grant_rules(user):
    """``(a spelling of the part above a grant, the regex that cuts it from an absolute path under the grant)``
    (``/srv/d/pub/p1.zarr`` to ``pub/p1.zarr``)."""
    from . import access
    kept = anchors_of(access.grants_of(user))
    rules, leads = [], []
    for real in kept:
        lead_text = above(real, kept[real])
        name = real[len(lead_text):].lstrip(os.sep)
        if not name:
            continue
        if folds() and _parts(lead_text):
            leads += [(lead, name) for lead in {lead_text, os.path.realpath(lead_text)}]
            continue
        if not lead_text.strip(os.sep):
            # the name is the whole path (``data/pub`` of ``/data/pub``): only the slash it starts with goes. Without this rule the
            # rule of a data directory would cut more, and two such folders would be one name
            rules += [(form, re.compile(_BEHIND + re.escape(form[:len(form) - len(end)]) + "(?=" + re.escape(end) + _AFTER + ")"))
                      for form, end in _whole_names(name)]
            continue
        names = "|".join(re.escape(n) for n in sorted(_forms(name), key=len, reverse=True))
        for lead in _forms(lead_text) | _forms(os.path.realpath(lead_text)):
            # the separator, then the grant's own name: the part above the grant is what goes
            rules.append((lead, re.compile(_BEHIND + re.escape(lead) + r"(?:[\\/]|%2F|%5C)+(?=(?:" + names + ")" + _AFTER + ")")))
    return rules + _windows_rules(leads, ())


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


def _with_probes(rules):
    """``(probes, rules)``: the shortest flat texts (:func:`_flat`) of which a text must hold one before any rule can match."""
    probes = []
    for flat in sorted({_flat(form) for form, _ in rules}, key=len):
        if not any(known in flat for known in probes):
            probes.append(flat)
    return probes, rules


def _rules(user):
    """``(probes, rules)``: the spellings to cut for ``user``, each with its regex, and the shortest flat texts (:func:`_flat`)
    of which a text must hold one before any rule can match."""
    rules = list(_grant_rules(user))
    if folds():
        return _with_probes(rules + _windows_rules((), _roots()))
    for root in _roots():
        rules += [(form, re.compile(_BEHIND + re.escape(form) + _AFTER + _separators(form))) for form in _forms(root)]
    return _with_probes(rules)


def _is_json(text):
    if text.lstrip()[:1] not in ("{", "[", '"'):
        return False
    try:
        json.loads(text, parse_int=str, parse_float=str)        # only whether it is JSON: no limit on a number's digits
    except (ValueError, RecursionError):
        return False
    return True


def _hide(text, probes, rules):
    flat = _flat(text).casefold() if folds() else _flat(text)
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
    small = text.casefold() if folds() else None
    for form, rule in rules:
        if form in (small or text):
            text = rule.sub("", text)
    return text


def hider(user):
    """:func:`hide` for ``user``, its rules read once: for many texts."""
    rules = _rules(user)
    return lambda text: _hide(text, *rules)


def hide(text, user):
    """``text`` as ``user`` (a restricted user) may be shown it. JSON stays JSON."""
    return hider(user)(text)


def shown(path):
    """``path`` as the current requester is shown it (itself for anyone not restricted)."""
    from . import access
    user = access.restricted_user() if has_request_context() else None
    return hide(path, user) if user and isinstance(path, str) else path


def name_read(value):
    """The local path or name ``value`` of a restricted user's request with each ``..`` taken back in the text, or None for one they are never shown.

    Nobody is shown a name that leads up out of the place it starts from, or that starts from a folder only the server knows.
    Whether one of those is there is nobody's to ask, so this does not look: no file is touched.
    """
    cleaned = os.path.normpath(value)
    parts = cleaned.split(os.sep)
    if parts[0] == ".." or "://" in value or any(os.path.expanduser(text) != text for text in (value, cleaned)):
        return None
    return None if os.path.isabs(cleaned) and next(filter(None, parts), "") == "proc" else cleaned


def candidates(user, value):
    """Every absolute path a restricted user's display spelling ``value`` may name, in the order :func:`resolve` looks.

    :func:`anchors` gives every grant a name that fits no folder of another, so there is one path, or the same path by two
    grants, one inside the other. Whether a path exists is not looked at.
    """
    from . import access
    cleaned = name_read(value)
    if cleaned is None or os.path.isabs(cleaned):
        return []
    names = cleaned.split(os.sep)
    found = []
    for real, depth in anchors_of(access.grants_of(user)).items():
        if names[:depth + 1] == real.split(os.sep)[-(depth + 1):]:
            candidate = above(real, depth) + os.sep + cleaned      # nothing is above a folder of the file system's root
            if candidate == real or candidate.startswith(real + os.sep):
                found.append(candidate)
    return found


def resolve(user, value):
    """The absolute path a restricted user's display spelling ``value`` names (the first of :func:`candidates`), or None.

    ``value`` is relative and starts with the display name of a granted folder or store (what
    :func:`access.display_path` makes: the grant's own name, with parent names where two grants share one).
    """
    return next(iter(candidates(user, value)), None)


def unclear(user, value, path):
    """Whether ``value``, which names no grant of ``user`` now, may be a name that was shown for another dataset of theirs than ``path``.

    A grant's name gets longer or shorter when another is added or taken away. ``value`` then still ends the path of its grant.
    """
    from . import access
    if not access.may_read(user, path) or not os.path.exists(path):
        return False            # it is answered as a dataset that is not there, whatever the grants hold: no need to look at each
    names = os.path.normpath(value).split(os.sep)
    here = os.path.realpath(path)
    for real in anchors_of(access.grants_of(user)):
        parts = [part for part in real.split(os.sep) if part]
        for length in range(1, min(len(parts), len(names)) + 1):
            if names[:length] == parts[-length:]:
                other = os.path.join(real or os.sep, *names[length:])
                if os.path.exists(other) and os.path.realpath(other) != here and access.may_read(user, other):
                    return True
    return False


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


def stored_names(user, doc):
    """``doc``, a panel set the restricted ``user`` sends, with each dataset named as it is stored. Returns ``doc``.

    A name they were shown for a dataset in the data directory becomes its path from there, the name every reader opens it
    by. Any other name stays as sent: they are shown the texts of their set as written, so it never holds a full path.
    """
    from . import permissions
    top = current_app.config.get("data_dir")
    top = os.path.abspath(os.path.expanduser(top)) if top else None

    def stored(value):
        path = resolve(user, value)
        return os.path.relpath(path, top) if path and top and path.startswith(top + os.sep) else value

    view = doc.get("view")
    store = view.get("store") if isinstance(view, dict) else None
    pending = [(doc, "dataset"), (store, "path")]
    nodes = [doc]
    while nodes:
        node = nodes.pop()
        for key, value in (node.items() if isinstance(node, dict) else enumerate(node)):
            if isinstance(value, (dict, list)):
                nodes.append(value)
            elif key in permissions._PANELSET_PATH_KEYS:
                pending.append((node, key))
    for holder, key in pending:
        if isinstance(holder, dict) and isinstance(holder.get(key), str) and holder[key]:
            holder[key] = stored(holder[key])
    return doc


def own(value, indent=None):
    """``value`` (a text, or a list or dict of them) as a mark for a JSON reply made whole, where the requester wrote it.

    Only for what this request sent or :func:`wrote` confirms, never for what merely equals it. A text may stand inside a
    longer one. Anyone not restricted, and a text that can hold no path, gets ``value`` itself.
    """
    from . import access
    if not isinstance(value, (str, list, dict)) or (isinstance(value, str) and not any(sign in value for sign in "/\\%")):
        return value
    if access.restricted_user() is None:
        return value
    if indent is None:
        text = current_app.json.dumps(value, separators=(",", ":"))
    else:
        text = json.dumps(value, indent=indent).replace("\n", "\n" + " " * indent)
    prefix, texts = g.setdefault("own_texts", (f"own-{secrets.token_hex(16)}-", []))
    texts.append(text)
    return f"{prefix}{len(texts) - 1}-"


def _with_own(body, marked):
    """``body``, a JSON text, with the texts :func:`own` marked in place of their marks."""
    prefix, texts = marked
    return re.sub(f'"{prefix}(\\d+)-"|{prefix}(\\d+)-',
                  lambda mark: texts[int(mark[1])] if mark[1] else texts[int(mark[2])][1:-1], body)


def wrote(doc):
    """Whether the restricted requester wrote the texts of the stored panel set ``doc``, while restricted."""
    from . import access, permissions
    user = access.restricted_user()
    return user is not None and permissions.texts_writer(doc) == user


def set_shown(doc, indent=None):
    """The stored panel set ``doc`` for a reply: to a restricted user without the hints, their own texts marked (:func:`own`)."""
    from . import access, permissions
    if not access.is_restricted_requester() or not isinstance(doc, dict):
        return doc
    mine = wrote(doc)
    doc = {key: value for key, value in scrub_panel_set(doc).items() if key != "texts_by"}
    if not mine:
        return doc
    return {key if key in permissions.SERVER_FIELDS else own(key): value if key in permissions.SERVER_FIELDS else own(value, indent)
            for key, value in doc.items()}


def _holds_a_path(text):
    """Whether ``text`` holds a full path, as it is or as the reader of JSON inside it gets it."""
    flat = _flat(text)
    # a character written as an escape counts as the character, as it does for the reader of JSON inside the text
    read_out = _ESCAPED.sub(lambda code: chr(int(code.group(1), 16)), flat) if "\\u" in flat else flat
    return any(_FULL_PATH.search(read) or _FULL_PATH_WINDOWS.search(read) or (("%2" in read or "\\u002" in read) and _FULL_PATH_ENCODED.search(read))
               for read in {text, flat, read_out})


def _error_shown(text, user, markup=False):
    """The error reply ``text`` as ``user`` may be shown it: each text of it that holds a full path is FULL_PATH_TEXT.

    Such a text often repeats what the request named. If only the server's own folders were cut from it, it would tell them from
    other paths. The part above a dataset of the user's own is cut first, so a text that names only that keeps its words; not
    where nothing was found, since that must read alike for every path (a link out of an own folder, too).
    """
    if not _NOT_FOUND.search(text):
        text = _hide(text, *_with_probes(_grant_rules(user)))

    def one(value):
        return FULL_PATH_TEXT if _holds_a_path(value) else value

    def walk(value):
        if isinstance(value, str):
            return one(value)
        if isinstance(value, list):
            return [walk(item) for item in value]
        if isinstance(value, dict):
            return {one(key): walk(item) for key, item in value.items()}
        return value

    if markup:                  # the addresses of a page's own files stand in its tags; they stay as they are, whatever path it is
        return FULL_PATH_TEXT if _holds_a_path(_TAG.sub(" ", text)) else text
    if not _is_json(text):
        return one(text)
    try:
        said = json.loads(text)
        kept = walk(said)
    except (ValueError, RecursionError):
        return json.dumps({"error": FULL_PATH_TEXT})
    return text if kept == said else json.dumps(kept)


#: The sign-in page is the same for everyone and repeats only what its visitor sent, so there is nothing of the server's in it.
#: Only the page: a check that refuses the request before it answers with JSON, which may name a path.
PUBLIC_FORMS = ("login_page", "login")


def _hide_reply(response):
    from flask import request
    from . import access
    public_form = request.endpoint in PUBLIC_FORMS and response.mimetype == "text/html"
    if (public_form or response.direct_passthrough or response.is_streamed or "Content-Encoding" in response.headers
            or not response.mimetype or not response.mimetype.startswith(TEXT_TYPES)):
        return response
    user, marked = access.restricted_user(), g.get("own_texts")
    if user is None and marked is None:
        return response
    body = response.get_data(as_text=True)
    if user is None:            # not restricted any more since the route marked the texts
        shown_body = _with_own(body, marked)
    elif response.status_code < 400:
        shown_body = hide(body, user)
        if marked:
            shown_body = _with_own(shown_body, marked)
    else:
        if marked:              # an error gives nobody's full path back
            body = _with_own(body, marked)
        shown_body = _error_shown(body, user, markup=response.mimetype == "text/html")
    if shown_body != body:
        response.set_data(shown_body)
    return response


def install(app):
    """Register the reply hook. Call after ``http_cache.install_gzip`` so it runs before the compression."""
    app.after_request(_hide_reply)
    # a reply written a chunk at a time (core/array_response.stream_names) names the path through this
    app.extensions["path_shown"] = shown
