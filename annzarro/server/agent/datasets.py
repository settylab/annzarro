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
from . import outside


def restricted(user_name) -> bool:
    """Whether this user may read only what was granted to them, and is shown no server path (``server/path_display.py``)."""
    return user_name is not None and access.is_restricted(user_name) and not access.is_admin(user_name)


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
#: only of what waits (:func:`moved`): the agent may go on with the dataset, and ask again
MOVED = Refused("Another file lies at that dataset's place now.", "Another file lies at the dataset's place now.",
                'Another file lies at a dataset\'s place now, so a proposal of "{agent}" for {dataset} ended.', "")


def written(user_name, text):
    """The path that ``text`` names: a restricted user is shown a dataset from the granted folder down (``pub/p1.zarr``), and their page
    sends that name back. Anything else, and everything of any other user, is returned as it came. It decides nothing: :func:`resolve` still asks whether the user may read what comes out."""
    if not isinstance(text, str) or not text or len(text) > 1000 or "\x00" in text or "://" in text or not restricted(user_name):
        return text
    return path_display.resolve(user_name, text) or text


def spelled(config, text) -> str:
    """The path ``text`` names, links in it as they are: from the data directory where it is relative, as the page reads it
    (``confinement.resolve_relative_dataset_paths``): a ".." is taken back in the text, not behind a link."""
    from annzarro.utils.paths import default_data_dir
    text, base = os.path.expanduser(text), os.path.expanduser(config.get("data_dir") or str(default_data_dir()))
    return text if os.path.isabs(text) else os.path.join(os.getcwd(), base, os.path.normpath(text))


def _as_page_reads(config, user_name, text) -> str:
    """:func:`spelled` for a text of the user's page or an agent. A relative one that is not below the data directory but is there from the
    server's working directory is that one, as the page's own requests read it: so the page's list spells every dataset where the data
    directory itself was given as a relative path. Never on a confined server or for a restricted user."""
    path = spelled(config, written(user_name, text))
    if os.path.isabs(os.path.expanduser(text)) or restricted(user_name) or confinement.is_confined(config) or os.path.exists(path):
        return path
    other = os.path.join(os.getcwd(), os.path.expanduser(text))
    return other if os.path.exists(other) else path


@outside.looks(user=True)
def resolve(config, user_name, text):
    """The real path of dataset ``text`` for the user ``user_name`` (None where login is off), or None when an agent may not use it."""
    if not isinstance(text, str) or not text or len(text) > 1000 or "\x00" in text or is_remote_path(text) or "://" in text:
        return None
    path = _as_page_reads(config, user_name, text)
    if restricted(user_name) and not os.path.isabs(text) and path_display.resolve(user_name, text) is None and path_display.unclear(user_name, text, path):
        return None         # a name that was shown for another dataset of theirs: the page answers as for one that is not there
    real = os.path.realpath(path)
    # every question is asked of every path, so that one that is not there and one the user may not read take the same work
    there = os.path.exists(real)
    inside = confinement.is_inside(real, confinement.allowed_roots(config))      # always: even where the server itself is not confined
    may = user_name is None or access.may_read(user_name, real)
    return real if there and inside and may else None


def is_open(config, user_name, stored, opened) -> bool:
    """Whether the dataset a row keeps as ``stored`` (:func:`file_of`) is the one the user's page has open and names ``opened`` (:func:`resolve`):
    the same real path, for this user, now. The one place that decides it; no name or part of a path does. In doubt it is not."""
    real = resolve(config, user_name, opened)
    return real is not None and file_of(config, user_name, stored) == real


@outside.looks
def real_of(config, stored) -> Optional[str]:
    """The real path that ``stored`` (an entry, a path) names, whether or not anything is there and whoever may read it."""
    if not isinstance(stored, str) or not stored or len(stored) > 1000 or "\x00" in stored or "://" in stored:
        return None
    return os.path.realpath(spelled(config, stored))


def _data_dir(config) -> str:
    from annzarro.utils.paths import default_data_dir
    return os.path.abspath(os.path.expanduser(config.get("data_dir") or str(default_data_dir())))


def _below(path, root) -> bool:
    return path.startswith(root.rstrip(os.sep) + os.sep)


def _top(root) -> bool:
    """Whether ``root`` is "/" (on Windows a drive or share) or a folder directly below it: a path cut to what lies below such a root is still the
    server's layout."""
    return _whole(os.path.dirname(root.rstrip(os.sep) or os.sep))


def file_of(config, user_name, kept):
    """:func:`resolve` for a text AnnZarro kept: the whole path (:func:`whole`), or in a grant of an earlier version a short one. A short one is
    from the data directory; for a restricted user it is none, since it could be read as a name they are shown for another dataset."""
    if isinstance(kept, str) and "\x00" not in kept and "://" not in kept and not os.path.isabs(os.path.expanduser(kept)):
        kept = None if restricted(user_name) else spelled(config, kept)
    return resolve(config, user_name, kept)


def whole(config, user_name, text) -> str:
    """What AnnZarro keeps of the dataset ``text`` that the user's page sent (:func:`resolve` allowed it): its whole path, links in it as they
    are, so that it means the same whatever folders the user is granted or loses later. Without a "." or an empty part (the data directory can
    be given as "."); a ".." stays, since it can stand behind a link."""
    drive, path = os.path.splitdrive(_as_page_reads(config, user_name, text))
    return drive + os.sep + os.sep.join(part for part in path.replace(os.altsep or os.sep, os.sep).split(os.sep) if part not in ("", "."))


def audited(kept) -> str:
    """A dataset in the administrator's log: its path, of a very long one the end, which holds the name."""
    return kept if len(kept) <= 300 else "…" + kept[-299:]


def _whole(root) -> bool:
    """Whether nothing is above ``root``."""
    return os.path.dirname(root) == root


@outside.looks(user=True)
def _name(config, user_name, stored) -> str:
    """What an agent is told the grant's dataset ``stored`` is called: the name the dataset button shows (from the data directory; for a
    restricted user from the granted folder down). Outside the data directory, where the button shows the whole path, it is named from the
    allowed root that holds it, or from its own folder where that root is at the top of the file system, so that it is never a server path."""
    base, path = _data_dir(config), spelled(config, stored)
    real, as_kept = os.path.realpath(path), os.path.abspath(path)
    if os.path.realpath(as_kept) != real:
        as_kept = real          # a ".." behind a link: the path without it is another one
    if restricted(user_name):
        return access.display_path(user_name, real).replace(os.sep, "/")
    for path, root in ((as_kept, base), (real, os.path.realpath(base))):      # as spelled first: a link in the data directory keeps its name
        if not _whole(root) and _below(path, root):
            return os.path.relpath(path, root).replace(os.sep, "/")
    for root in confinement.allowed_roots(config):
        if _below(real, root):
            top = os.path.dirname(os.path.dirname(real)) if _top(root) else os.path.dirname(root.rstrip(os.sep))
            return os.path.relpath(real, top).replace(os.sep, "/")
    return os.path.basename(real)


def _told_before(grant) -> list:
    """``[(name, the grant's own entry)]`` of every name its agent was told: at Allow and Add (``called``), and since
    (``once_called``): :func:`note_told`, the first use under the rule (:mod:`.every`), and of a dataset that was taken away, with its real path."""
    return [(name, stored) for stored, name in (grant.get("called") or {}).items()] + list((grant.get("once_called") or {}).items())


def names(config, user_name, grant) -> dict:
    """``{the grant's own entry: the agent's name of it}``, each name once (two roots may hold the same relative path). A restricted user's agent
    is told the names their page shows (:func:`shown`).

    The name told when the user gave the dataset (``grant["called"]``) stays, whatever folders are added or taken back since, unless it holds a
    folder above what a restricted user is shown now. No name an agent was ever told of one dataset is told of another."""
    from . import every
    entries, called, before = grant["datasets"], grant.get("called") or {}, _told_before(grant)
    hidden, of_page = restricted(user_name), shown(config, user_name, entries)
    out, taken = {}, set()
    for stored in entries:
        name = called.get(stored)
        if name is None or name in taken or hidden and not ("/" + _name(config, user_name, stored)).endswith("/" + name):
            others = taken | {name for name, holder in before if holder != stored and (holder in entries or real_of(config, holder) != real_of(config, stored))} | {name for holder, name in of_page.items() if holder != stored}
            name = first = of_page[stored] if hidden else _name(config, user_name, stored)
            n = 1
            while name in others or grant.get("every_from") and every.another(grant, name, real_of(config, stored)):
                n += 1
                name = f"{first} ({n})"
        taken.add(name)
        out[stored] = name
    return out


def note_told(config, user_name, grant) -> None:
    """Keep the names an agent is told now that are not those of Allow and Add, so that none of them passes to another dataset later. Written only
    where a name is new, which takes a change of the user's folders."""
    known, called = {name for name, _ in _told_before(grant)}, grant.get("called") or {}
    new = {name: stored for stored, name in names(config, user_name, grant).items() if stored in called and name not in known}
    if new:
        from . import store

        def add(data):
            if grant["id"] in data["grants"]:
                data["grants"][grant["id"]].setdefault("once_called", {}).update(new)
        store.update(config, add)


@outside.looks
def _real(config, stored) -> str:
    return os.path.realpath(spelled(config, stored))


def shown(config, user_name, paths) -> dict:
    """``{path: what the page calls it}``, the same in any order: the name of :func:`names`; two spellings of one dataset share it, and two
    datasets that would bear one name take as many of their parent folders as tell them apart. A restricted user's are numbered in the
    order of their real paths instead: the folders above a grant are not theirs to learn."""
    real = {p: _real(config, p) for p in paths}
    out = {p: _name(config, user_name, p) for p in paths}
    numbered = restricted(user_name)
    lengths = {}
    while True:
        held = {}
        for p in paths:
            held.setdefault(out[p], {})[real[p]] = None
        name = next((name for name in sorted(held) if len(held[name]) > 1), None)
        if name is None:
            break
        same, apart = [p for p in out if out[p] == name], sorted(held[name])
        if numbered:
            for p in same:
                n = apart.index(real[p])
                out[p] = f"{name} ({n + 1})" if n else name
            continue
        parts = {r: r.split(os.sep) for r in apart}
        depth = max(lengths.get(r, 1) for r in apart) + 1
        while depth < max(map(len, parts.values())) and len({tuple(v[-depth:]) for v in parts.values()}) < len(apart):
            depth += 1
        for p in same:          # a longer name can be another one's: then those two are looked at again
            lengths[real[p]] = depth
            out[p] = "/".join(parts[real[p]][-depth:])
    return out


def said(config, user_name, stored):
    """What a record calls the dataset ``stored``: for a restricted user the name they are shown. A sentence shortens what it quotes, and
    a path that was shortened is no longer known for one when the reply leaves the folders above a grant out."""
    return shown(config, user_name, [stored])[stored] if stored and restricted(user_name) else stored


def of_rows(rows) -> list:
    """The datasets that agents' rows, drawings, proposals, guides and records name."""
    return [d for row in rows for d in [*(row.get("datasets") or ([row["dataset"]] if row.get("dataset") else [])), *(row.get("every") or {}).get("read", ())]]


def for_page(user_name, rows, names_of) -> tuple:
    """``(rows, names)``: grants, drawings and proposals as the page of ``user_name`` is told them, and ``{what a row calls a dataset:
    what the page calls it}``. ``names_of``: :func:`shown` of all that the page tells at once, since names are told apart only among those. A restricted user's rows name each dataset once, by the name they are shown: two paths cut to one name
    by the reply would be one key twice. Of an agent's names of its datasets (``agent_calls``: :func:`names`) only those stay that the page
    says otherwise."""
    rows = [{**row, "agent_calls": {d: name for d, name in row["agent_calls"].items() if name != names_of.get(d, name)}} if "agent_calls" in row else row
            for row in rows]
    mine = {d: names_of[d] for d in of_rows(rows)}
    if not restricted(user_name):
        return rows, mine
    out = []
    for row in rows:
        row = dict(row)
        if row.get("dataset"):
            row["dataset"] = names_of[row["dataset"]]
        if "datasets" in row:
            row["datasets"] = list(dict.fromkeys(names_of[d] for d in row["datasets"]))
        if row.get("every"):
            row["every"] = {**row["every"], "read": [names_of[d] for d in row["every"]["read"]]}
        if "scopes" in row:         # of two spellings of one dataset the first counts (``named_in_grant``)
            scopes, row["scopes"] = row["scopes"], {}
            for stored, scope in scopes.items():
                row["scopes"].setdefault(names_of[stored], scope)
        if "marks" in row:
            row["marks"] = {names_of[stored]: its for stored, its in reversed(row["marks"].items())}
        if "agent_calls" in row:
            row["agent_calls"] = {names_of[stored]: name for stored, name in row["agent_calls"].items()}
        out.append(row)
    return out, {name: name for name in mine.values()}


def named_in_grant(config, user_name, grant, text, kept=False):
    """The grant's own entry for the dataset ``text`` (the entry, the name an agent was told, or a path) when the user can still read it,
    else None. Records and answers name a dataset by this, never by what a caller wrote (M2-CONTRACT 3h item 6, C3). A dataset the agent has
    under the rule (:mod:`.every`) has no entry: it is named by its path.

    ``text`` is what an agent says: the name it was told, else an entry or a path. With ``kept`` it is what AnnZarro kept or the user's page
    sends: an entry or a path, and never a name an agent was told, which may be the spelling of another entry. Only then may it be the path of a
    dataset under the rule; an agent has to use a name of the rule's list, and a name it was told of a dataset stays that one's. Raises
    ``every.Busy`` where the list is not known yet."""
    from . import every
    now = grants_clock()
    ruled = every.in_force(config, grant, now)
    if not kept:
        told = _told_name(config, user_name, grant, text)
        named = None if told is None else _given(config, user_name, grant, told)
        if named is None and ruled:
            path = every.called(config, user_name, grant, text, now)
            named = path and (_given(config, user_name, grant, path) or path)          # one given by name too is that entry
        if named is not None or told is not None:
            return named
    entry = _entry(config, user_name, grant, text, kept)
    named = _given(config, user_name, grant, text if entry is None else entry, entry is None)
    if not kept and named is not None and every.another(grant, text, real_of(config, named)):
        return None                 # the page's name of it, which the rule's list called another one by
    if named is None and kept and ruled:
        path = _flat(config, user_name, text)
        named = path if path is not None and every.holds(config, user_name, grant, path, now) else None
    return named


def grants_clock():
    from . import grants
    return grants.clock()


def _flat(config, user_name, text) -> Optional[str]:
    """:func:`whole` without the ".." that no link stands before, as the rule's list spells a dataset; None where there is nothing to open."""
    if resolve(config, user_name, text) is None:
        return None
    path = whole(config, user_name, text)
    flat = os.path.abspath(path)
    return flat if os.path.realpath(flat) == os.path.realpath(path) else path


def holders(config, user_name, grant) -> dict:
    """``{name: the datasets it was ever told of}``, for :func:`free`."""
    out = {}
    for name, stored in [*_told_before(grant), *((name, stored) for stored, name in names(config, user_name, grant).items())]:
        out.setdefault(name, []).append(stored)
    return out


def free(config, held, name, path) -> bool:
    """Whether the dataset at ``path`` may be called ``name``: not where the agent was told that name of another one (``held``: :func:`holders`)."""
    return all(stored == path or real_of(config, stored) == os.path.realpath(path) for stored in held.get(name, ()))


def _given(config, user_name, grant, text, by_page=False):
    """The grant's own entry for the dataset that ``text`` names, when the user can still read it. ``by_page``: read as the page reads it."""
    real = resolve(config, user_name, text) if by_page else file_of(config, user_name, text)
    if real is None:
        return None
    for named in grant["datasets"]:
        if file_of(config, user_name, named) == real:
            return named
    return None


def _told_name(config, user_name, grant, text):
    """The dataset that the agent of ``grant`` is told is called ``text``, or was told so before, whether or not the grant still has it; or None."""
    found = next((stored for stored, name in names(config, user_name, grant).items() if name == text), None)
    return found if found is not None else next((stored for name, stored in _told_before(grant) if name == text), None)


def _entry(config, user_name, grant, text, kept):
    """The dataset of the grant that ``text`` means (``kept``: see :func:`named_in_grant`), whether or not it can be used now, or None: the one the
    agent calls so or was told so before, though that one is not in the grant any more; else the one the user's page calls so now; else the entry
    itself. A dataset that is not in the grant is never looked for."""
    from . import every
    if not kept:
        told = _told_name(config, user_name, grant, text)
        if told is not None:
            return told
        found = next((stored for stored, name in shown(config, user_name, grant["datasets"]).items() if name == text), None)
        if found is not None and not every.another(grant, text, real_of(config, found)):
            return found
    return text if text in grant["datasets"] else None


def told_as(config, user_name, grant, stored) -> str:
    """The name the agent of ``grant`` is told of the dataset AnnZarro kept as ``stored``. Every answer to an agent that says which dataset it is
    about says this: the entry may be spelled as the name of another one."""
    return names(config, user_name, grant).get(named_in_grant(config, user_name, grant, stored, kept=True), stored)


def refusal(config, user_name, grant, text, kept=False) -> Optional[Refused]:
    """None when the agent of ``grant`` may use the dataset ``text`` now, else which of the two it is. The one place that decides it:
    every tool, every end of a proposal or a drawing and every page reply takes its words from the answer. With ``grant`` None it is asked
    for the user alone (what they may see of a drawing whose agent is gone), and ``text`` is the name a record keeps. ``kept``: as in
    :func:`named_in_grant`."""
    if grant is not None:
        if named_in_grant(config, user_name, grant, text, kept) is not None:
            return None
        text = _entry(config, user_name, grant, text, kept)
        if text not in grant["datasets"]:       # none, or one whose name this agent was told and that is not in the grant any more
            return NOT_GIVEN
    elif file_of(config, user_name, text) is not None:
        return None
    return UNREADABLE


def moved(config, user_name, row) -> Optional[Refused]:
    """:data:`MOVED` when the waiting proposal or drawing ``row`` was made for another file (``row["real"]``) than its dataset names now: a link
    in the data directory was pointed elsewhere. A dataset written anew at its place is the same one."""
    return MOVED if row.get("real") not in (None, file_of(config, user_name, row["dataset"])) else None


def in_grant(config, user_name, grant, text, kept=False):
    """The real path of ``text`` when it is one of the grant's datasets and the user can still read it, else None."""
    named = named_in_grant(config, user_name, grant, text, kept)
    return None if named is None else file_of(config, user_name, named)


#: a server path begins here: not inside a longer path or a name (a URL's "://" does begin one)
_STARTS = r"(?:(?<![\w.~/-])|(?<=://))"
#: the same on Windows, where a path begins with a drive or a share: also behind the third slash of "file:///C:/"
_STARTS_WINDOWS = r"(?<![\w.~-])"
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
                below.setdefault(lead + os.sep, []).append(_as_regex(real[len(lead) + 1:]))
        out = {lead: ("", f"(?=(?:{'|'.join(granted)}){_ENDS})") for lead, granted in below.items()}
    for root in confinement.allowed_roots(config):
        key = root.rstrip(os.sep) + os.sep
        if _top(root):      # the folders below go too: only the last part of such a path is kept
            out[key] = ("", r"(?:[^/\s'\"]+/)*" + (r"(?=[^/\s'\"])" if key == os.sep else "") if not path_display.folds() else r"(?:[^\\/\s'\"]+[\\/]+)*")
        else:
            out[key] = (os.path.basename(root.rstrip(os.sep)) + "/", "")
    for root in (base, os.path.realpath(base)):
        if not _whole(root):
            out[root.rstrip(os.sep) + os.sep] = ("", "")
    for stored, name in names(config, user_name, grant).items():
        kept_as = spelled(config, stored)
        for path in (stored, kept_as, os.path.realpath(kept_as)):
            if os.path.isabs(path):
                out[path] = (name, _ENDS)
    return out


def _as_regex(path) -> str:
    """The regex for ``path``: as it is; on Windows in every spelling, a separator at its end with it."""
    if not path_display.folds():
        return re.escape(path)
    return path_display.spelled(path, encoded=False) + (r"[\\/]+" if path.endswith(os.sep) else "")


def path_cut(config, user_name, grant):
    """``cut(text)``: one string as an agent is told it, without a server path. Its rules are read at the first string that can hold one.

    One pass over each string, the longest path first at every place: nothing written is read again, and a path is taken only where it
    begins, so a root that recurs inside a name stays there. For a restricted user what their page is not shown goes as well."""
    def rules():
        rewrites = _rewrites(config, user_name, grant)
        order = sorted(rewrites, key=len, reverse=True)
        starts, flags = (_STARTS_WINDOWS, re.IGNORECASE) if path_display.folds() else (_STARTS, 0)
        pattern = re.compile(starts + "(?:" + "|".join(f"({_as_regex(path)}){rewrites[path][1]}" for path in order) + ")", flags)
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


def _user_name(grant) -> Optional[str]:
    """The signed-in name of the grant's user, or None."""
    user = str(grant.get("user") or "")
    return user[5:] if user.startswith("user:") else None


def values_allowed(config, grant, name) -> bool:
    """Whether this agent may learn data values of the dataset its grant calls ``name``: ``agent.values`` and the grant's scope. Without it
    a panel set is checked without looking a focused cell up, which would answer "is there a cell of this name" (L24)."""
    return values_refused(config, grant, name) is None


def values_refused(config, grant, name, told=None):
    """Why this agent may not learn data values of ``name``, as ``(code, sentence)``, or None where it may: a user is not sent to a tick that is
    not offered here. ``told``: what the agent calls that dataset (:func:`told_as`)."""
    from . import grants
    if not settings.setting(config, "agent.values"):
        return "values_not_offered", errors.sentence("values_not_offered")
    if not grants.scope_of(config, _user_name(grant), grant, name)["values"]:
        return "values_scope_needed", errors.sentence("values_scope_needed", dataset=label(told or name), agent=label(grant.get("name")))
    return None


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

