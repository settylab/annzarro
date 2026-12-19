"""Which dataset an agent's grant names, and whether it still may be read (amendment 1: the user's access and less).

``resolve`` turns what a page or an agent wrote into the real path of a dataset this server may open for ``user`` through an agent, or
None. It is the one place both Allow and every tool ask, so the answer cannot differ between them. An agent never gets more than the
signed-in user: a dataset outside the data directories is refused even for an administrator, a restricted user keeps their grants,
and remote stores are not reachable by agents in M2.
"""
from __future__ import annotations

import os
import re
from typing import NamedTuple, Optional

from annzarro.agent.describe import label, without_paths

from annzarro.core.remote import is_remote_path
from annzarro.server import access, confinement, path_display
from annzarro.server.policy import agents as settings
from . import errors


def restricted(user_name) -> bool:
    """Whether this user may read only what was granted to them, and is shown no server path (``server/path_display.py``)."""
    return user_name is not None and access.is_restricted(user_name) and not access.is_admin(user_name)


#: what a refusal adds where two datasets bear the name (it is otherwise the refusal of a dataset that does not exist)
NAMESAKES_PAGE = "More than one of your datasets has this name, so none of them can be given to an agent. Ask an administrator to rename one of the granted folders."
NAMESAKES_AGENT = ("More than one of the user's datasets has this name, so none of them is used. Tell the user: an administrator can rename one "
                   "of the granted folders.")


class Refused(NamedTuple):
    """Why an agent may not use a dataset now (:func:`refusal`), in the words of every place that tells it. Its code is ``not_in_scope``."""
    sentence: str                       # what the agent is told that asks
    ended: str                          # why a proposal or a drawing of it ended: the agent and the page both read it
    record: str                         # the same for the user's Activity, over ``agent`` and ``dataset``
    asked: str                          # the user's Activity when the agent asks for it, over ``agent``
    next: Optional[str] = None          # what the agent can do
    page_next: Optional[str] = None     # what the user can do

    @property
    def for_agent(self) -> dict:
        return {"next": self.next} if self.next else {}

    @property
    def for_page(self) -> dict:
        return {"next": self.page_next} if self.page_next else {}


NOT_GIVEN = Refused(errors.sentence("not_in_scope"), "The agent's access ended.",
                    'An agent no longer has a dataset, so a proposal of "{agent}" for {dataset} ended.',
                    '"{agent}" asked for a dataset it was not given.')
#: removed, moved out of the data directories or no longer the user's to read: which of them it is, the agent is not told
UNREADABLE = Refused("AnnZarro cannot open that dataset for the user now, so this agent cannot use it.",
                     "AnnZarro cannot open the dataset for the user now.",
                     'AnnZarro cannot open a dataset for you now, so a proposal of "{agent}" for {dataset} ended.',
                     '"{agent}" asked for a dataset that AnnZarro cannot open for you now.')
NAMESAKE = Refused("Another of the user's datasets has the same name as that one, so this agent cannot use it.",
                   "Another of the user's datasets has the same name, so no agent can use either. An administrator can rename one of the granted folders.",
                   'Two of your datasets have the same name, so a proposal of "{agent}" for {dataset} ended.',
                   '"{agent}" asked for a dataset that has the same name as another of yours.', NAMESAKES_AGENT, NAMESAKES_PAGE)


def _meant(user_name, name) -> dict:
    """``{real path: path}`` of every dataset that the name ``name``, as a restricted user is shown it, stands for: there, and readable."""
    found = {}
    for path in path_display.candidates(user_name, name):
        real = os.path.realpath(path)
        if os.path.exists(real) and access.may_read(user_name, real):
            found.setdefault(real, path)
    return found


def written(user_name, text):
    """The path that ``text`` names: a restricted user is shown a dataset from the granted folder down (``pub/p1.zarr``), and their page
    sends that name back. None for a name that two datasets bear: never the first of them. Anything else, and everything of any other
    user, is returned as it came. It decides nothing: :func:`resolve` still asks whether the user may read what comes out."""
    if not isinstance(text, str) or not text or len(text) > 1000 or "\x00" in text or "://" in text or not restricted(user_name):
        return text
    found = list(_meant(user_name, text).values())
    if len(found) > 1:
        return None
    return found[0] if found else path_display.resolve(user_name, text) or text


def resolve(config, user_name, text):
    """The real path of dataset ``text`` for the user ``user_name`` (None where login is off), or None when an agent may not use it."""
    if not isinstance(text, str) or not text or len(text) > 1000 or "\x00" in text or is_remote_path(text) or "://" in text:
        return None
    text = written(user_name, text)
    if text is None:
        return None
    data_dir = config.get("data_dir")
    from annzarro.utils.paths import default_data_dir
    base = data_dir or str(default_data_dir())
    real = os.path.realpath(os.path.join(base, os.path.expanduser(text)))
    if not os.path.exists(real):
        return None
    if not confinement.is_inside(real, confinement.allowed_roots(config)):      # always: even where the server itself is not confined
        return None
    if user_name is not None and not access.may_read(user_name, real):
        return None
    if restricted(user_name) and len(_meant(user_name, access.display_path(user_name, real))) > 1:
        return None         # however it was written: the page opens a dataset by its shown name, and this one's means another too
    return real


def unnumbered(name) -> str:
    """A name without the number :func:`shown` gives the second dataset of it."""
    return re.sub(r" \(\d+\)$", "", name)


def has_namesake(config, user_name, text) -> bool:
    """Whether ``text`` (a shown name, numbered or not, or the path of a dataset the user may read) is refused because two datasets bear
    its name."""
    if not isinstance(text, str) or not text or len(text) > 1000 or "\x00" in text or "://" in text or not restricted(user_name):
        return False
    if len(_meant(user_name, unnumbered(text))) > 1:
        return True
    real = os.path.realpath(os.path.join(_data_dir(config), os.path.expanduser(text)))
    return access.may_read(user_name, real) and len(_meant(user_name, access.display_path(user_name, real))) > 1


def _data_dir(config) -> str:
    from annzarro.utils.paths import default_data_dir
    return os.path.abspath(os.path.expanduser(config.get("data_dir") or str(default_data_dir())))


def _below(path, root) -> bool:
    return path.startswith(root.rstrip(os.sep) + os.sep)


def _top(root) -> bool:
    """Whether ``root`` is "/" or a folder directly below it: a path cut to what lies below such a root is still the server's layout."""
    return os.path.dirname(root.rstrip(os.sep) or os.sep) == os.sep


def _name(config, user_name, stored) -> str:
    """What an agent is told the grant's dataset ``stored`` is called: the name the dataset button shows (from the data directory; for a
    restricted user from the granted folder down). Outside the data directory, where the button shows the whole path, it is named from the
    allowed root that holds it, or from its own folder where that root is at the top of the file system, so that it is never a server path."""
    base = _data_dir(config)
    spelled = os.path.abspath(os.path.join(base, os.path.expanduser(stored)))
    real = os.path.realpath(spelled)
    if restricted(user_name):
        return access.display_path(user_name, real).replace(os.sep, "/")
    for path, root in ((spelled, base), (real, os.path.realpath(base))):      # as spelled first: a link in the data directory keeps its name
        if root != os.sep and _below(path, root):
            return os.path.relpath(path, root).replace(os.sep, "/")
    for root in confinement.allowed_roots(config):
        if _below(real, root):
            top = os.path.dirname(os.path.dirname(real)) if _top(root) else os.path.dirname(root.rstrip(os.sep))
            return os.path.relpath(real, top).replace(os.sep, "/")
    return os.path.basename(real)


def names(config, user_name, grant) -> dict:
    """``{the grant's own entry: the agent's name of it}``, each name once (two roots may hold the same relative path). A restricted
    user's agent is told the names their page shows (:func:`told`)."""
    if restricted(user_name):
        return told(config, user_name, grant["datasets"])
    out, taken = {}, set()
    for stored in grant["datasets"]:
        name = first = _name(config, user_name, stored)
        n = 1
        while name in taken:
            n += 1
            name = f"{first} ({n})"
        taken.add(name)
        out[stored] = name
    return out


def shown(config, user_name, paths) -> dict:
    """``{path: what the page calls it}``, the same in any order: the name of :func:`names`; two spellings of one dataset share it, and two
    datasets that would bear one name take as many of their parent folders as tell them apart. A restricted user's are numbered in the
    order of their real paths instead: the folders above a grant are not theirs to learn."""
    base = _data_dir(config)
    real = {p: os.path.realpath(os.path.join(base, os.path.expanduser(p))) for p in paths}
    out = {p: _name(config, user_name, p) for p in paths}
    numbered = restricted(user_name)
    for name in set(out.values()):
        same = [p for p in out if out[p] == name]
        apart = sorted({real[p] for p in same})
        if len(apart) < 2:
            continue
        if numbered:
            for p in same:
                n = apart.index(real[p])
                out[p] = f"{name} ({n + 1})" if n else name
            continue
        parts = {r: r.split(os.sep) for r in apart}
        depth = 2
        while depth < max(map(len, parts.values())) and len({tuple(v[-depth:]) for v in parts.values()}) < len(apart):
            depth += 1
        for p in same:
            out[p] = "/".join(parts[real[p]][-depth:])
    return out


def told(config, user_name, paths) -> dict:
    """:func:`shown`, with a number that does not depend on which datasets were asked for: for a restricted user it counts every dataset
    of theirs that bears the name. The page and the agents both name by this."""
    paths, also = list(dict.fromkeys(paths)), []
    if restricted(user_name):
        base = _data_dir(config)
        for path in paths:
            real = os.path.realpath(os.path.join(base, os.path.expanduser(path)))
            also += _meant(user_name, access.display_path(user_name, real))
    names_of = shown(config, user_name, list(dict.fromkeys(paths + also)))
    return {path: names_of[path] for path in paths}


def said(config, user_name, stored):
    """What a record calls the dataset ``stored``: for a restricted user the name they are shown. A sentence shortens what it quotes, and
    a path that was shortened is no longer known for one when the reply leaves the folders above a grant out."""
    return told(config, user_name, [stored])[stored] if stored and restricted(user_name) else stored


def for_page(config, user_name, rows) -> tuple:
    """``(rows, names)``: grants, drawings and proposals as the page of ``user_name`` is told them, and ``{what a row calls a dataset:
    what the page calls it}``. A restricted user's rows name each dataset once, by the name they are shown: two paths cut to one name
    by the reply would be one key twice."""
    names_of = told(config, user_name, [d for row in rows for d in row.get("datasets") or ([row["dataset"]] if row.get("dataset") else [])])
    if not restricted(user_name):
        return rows, names_of
    out = []
    for row in rows:
        row = dict(row)
        if row.get("dataset"):
            row["dataset"] = names_of[row["dataset"]]
        if "datasets" in row:
            row["datasets"] = list(dict.fromkeys(names_of[d] for d in row["datasets"]))
        if "scopes" in row:         # of two spellings of one dataset the first counts (``named_in_grant``)
            scopes, row["scopes"] = row["scopes"], {}
            for stored, scope in scopes.items():
                row["scopes"].setdefault(names_of[stored], scope)
        out.append(row)
    return out, {name: name for name in names_of.values()}


def named_in_grant(config, user_name, grant, text):
    """The grant's own entry for the dataset ``text`` (the entry, the name an agent was told, or a path) when the user can still read it,
    else None. Records and answers name a dataset by this, never by what a caller wrote (M2-CONTRACT 3h item 6, C3)."""
    if text not in grant["datasets"]:
        text = next((stored for stored, name in names(config, user_name, grant).items() if name == text), text)
    real = resolve(config, user_name, text)
    if real is None:
        return None
    for named in grant["datasets"]:
        if resolve(config, user_name, named) == real:
            return named
    return None


def _entry(config, user_name, grant, text):
    """The grant's own entry that ``text`` means, whether or not it can be used now, or None: the entry itself, the name an agent is told
    (with or without its number) or was told when the user gave it. A dataset that is not in the grant is never looked for."""
    if text in grant["datasets"]:
        return text
    told_now, before = names(config, user_name, grant), grant.get("called") or {}
    for means in (lambda stored: told_now[stored] == text,
                  lambda stored: unnumbered(told_now[stored]) == text and has_namesake(config, user_name, stored),
                  lambda stored: before.get(stored) == text):
        found = next(filter(means, grant["datasets"]), None)
        if found is not None:
            return found
    return None


def refusal(config, user_name, grant, text) -> Optional[Refused]:
    """None when the agent of ``grant`` may use the dataset ``text`` now, else which of the three it is. The one place that decides it:
    every tool, every end of a proposal or a drawing and every page reply takes its words from the answer. With ``grant`` None it is asked
    for the user alone (what they may see of a drawing whose agent is gone), and ``text`` is the name a record keeps."""
    if grant is not None:
        if named_in_grant(config, user_name, grant, text) is not None:
            return None
        text = _entry(config, user_name, grant, text)
        if text is None:
            return NOT_GIVEN
    elif resolve(config, user_name, text) is not None:
        return None
    return NAMESAKE if has_namesake(config, user_name, text) else UNREADABLE


def in_grant(config, user_name, grant, text):
    """The real path of ``text`` when it is one of the grant's datasets and the user can still read it, else None."""
    named = named_in_grant(config, user_name, grant, text)
    return None if named is None else resolve(config, user_name, named)


#: a server path begins here: not inside a longer path or a name (a URL's "://" does begin one)
_STARTS = r"(?:(?<![\w.~/-])|(?<=://))"
#: a dataset's path ends here: "a.zarr" is not the start of "a.zarr2" or "a.zarr.bak"
_ENDS = r"(?![\w~-]|\.\w)"


def _rewrites(config, user_name, grant) -> dict:
    """``{a server path: (what an agent reads instead, what the match takes or needs after it)}``."""
    base = _data_dir(config)
    out = {}
    if restricted(user_name):       # a path below one of the user's grants is told from the granted folder down, as their page shows it
        below = {}
        for real, kept in path_display.anchors(access.grants_of(user_name).active()).items():
            lead = path_display.above(real, kept)
            if lead:
                below.setdefault(lead + os.sep, []).append(re.escape(real[len(lead) + 1:]))
        out = {lead: ("", f"(?=(?:{'|'.join(granted)}){_ENDS})") for lead, granted in below.items()}
    for root in confinement.allowed_roots(config):
        key = root.rstrip(os.sep) + os.sep
        if _top(root):      # the folders below go too: only the last part of such a path is kept
            out[key] = ("", r"(?:[^/\s'\"]+/)*" + (r"(?=[^/\s'\"])" if key == os.sep else ""))
        else:
            out[key] = (os.path.basename(root.rstrip(os.sep)) + "/", "")
    for root in (base, os.path.realpath(base)):
        if root != os.sep:
            out[root.rstrip(os.sep) + os.sep] = ("", "")
    for stored, name in names(config, user_name, grant).items():
        spelled = os.path.abspath(os.path.join(base, os.path.expanduser(stored)))
        for path in (stored, spelled, os.path.realpath(spelled)):
            if os.path.isabs(path):
                out[path] = (name, _ENDS)
    return out


def path_cut(config, user_name, grant):
    """``cut(text)``: one string as an agent is told it, without a server path. Its rules are read at the first string that can hold one.

    One pass over each string, the longest path first at every place: nothing written is read again, and a path is taken only where it
    begins, so a root that recurs inside a name stays there. For a restricted user what their page is not shown goes as well."""
    def rules():
        rewrites = _rewrites(config, user_name, grant)
        order = sorted(rewrites, key=len, reverse=True)
        pattern = re.compile(_STARTS + "(?:" + "|".join(f"({re.escape(path)}){rewrites[path][1]}" for path in order) + ")")
        hide = path_display.hider(user_name) if restricted(user_name) else str
        return lambda text: hide(pattern.sub(lambda m: rewrites[order[m.lastindex - 1]][0], text))

    return _when_needed(rules)


def _when_needed(rules):
    """``rules()``, a function of one string, made once and only for a string that can hold a path."""
    made = []

    def cut(text):
        if "/" not in text and "\\" not in text and "%" not in text:
            return text
        if not made:
            made.append(rules())
        return made[0](text)
    return cut


def telling(config, user_name, grant):
    """While this runs, every text is made for the agent of ``grant``: its paths are cut before names are looked for in it and before it is shortened
    (``describe.without_paths``). Around every tool call (``tools.call``), and around what a page reports for an agent to read. A no-op without a grant."""
    return without_paths(None if grant is None else path_cut(config, user_name, grant))


def showing(user_name):
    """While this runs, every text is made for the page of ``user_name``: a restricted user's loses its paths before it is shortened. The reply hook
    (``server/path_display.py``) cuts those that are left, but no longer knows one that was shortened."""
    return without_paths(_when_needed(lambda: path_display.hider(user_name)) if restricted(user_name) else None)


def for_agent(config, user_name, grant, payload):
    """``payload`` (what a tool is about to answer) with every server path written as the agent's name of the dataset, and any other path
    below the data directory or an allowed root cut to its part below. The one place a path is taken out of an answer: the grant keeps
    what the page sent, which is what resolves.

    It is the last look at an answer. What the tool shortens or withholds names in had its paths cut before that, by the same
    :func:`path_cut` (:func:`telling`)."""
    cut = path_cut(config, user_name, grant)

    def walk(value):
        if isinstance(value, str):
            return cut(value)
        if isinstance(value, dict):
            return {walk(k): walk(v) for k, v in value.items()}
        if isinstance(value, (list, tuple)):
            return [walk(v) for v in value]
        return value
    return walk(payload)


def values_allowed(config, grant, name) -> bool:
    """Whether this agent may learn data values of the dataset its grant calls ``name``: ``agent.values`` and the grant's scope. Without it
    a panel set is checked without looking a focused cell up, which would answer "is there a cell of this name" (L24)."""
    return bool(settings.setting(config, "agent.values")) and bool((grant.get("scopes") or {}).get(name, {}).get("values"))


def missing_set(real, document):
    """The names (labels) of the sets the dataset stores when ``document`` asks for one it does not have (``dataset:NAME``, or the
    default where there is none); None when the set is there, is a document, or the listing cannot be read (the check then says so).
    A name the dataset's maker chose is answered as a whole value, never inside a sentence (M2-CONTRACT 3h item 6, C2)."""
    if document is not None and not (isinstance(document, str) and document.startswith("dataset:")):
        return None
    from annzarro.headless.errors import InputError
    from annzarro.headless.sources import list_panel_sets
    try:
        sets = list_panel_sets(real)
    except InputError:
        return None
    wanted = None if document is None else document[len("dataset:"):]
    there = any(s["default"] for s in sets) if wanted is None else any(wanted in (s["key"], s["name"]) for s in sets)
    return None if there else [label(s["name"]) for s in sets][:100]

