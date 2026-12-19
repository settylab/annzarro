"""What the page of a restricted user receives of an agent's document and texts.

No reply shows a restricted user a server path (``server/path_display.py``): the reply hook cuts every string of it, the keys of an object
too. A document cut on its way out would be another one than was checked and hashed, and a key could become one that only the user may set.
:func:`as_shown` is therefore the one place that decides what such a page gets, for a proposal, for the drawing it is compared with, for a
drawing's own document and for the texts beside them:

1. the paths are cut from string values, never from keys;
2. ``make`` (the lane's own cleaning, which drops the keys that are the user's) runs on what is left;
3. hiding the canonical text must then change nothing, or the set is refused (:class:`PathLeft`).

The caller takes the hash last, of what this returns.

A set the dataset stores can also hold cell names, which an agent without Values is told only as placeholders (``told.py``). The two rules
do meet in one string: a folder's name can hold a cell's, and a name can stand alone only once its folder is gone. What keeps both is their order,
**paths first, then names**, and it is kept in one place for every tool and every user, not here: ``describe.without_paths``, which ``tools.call``
sets. This module cuts the document itself, for the user's page: what is checked, hashed and stored is what :func:`as_shown` returned, and
``told.make`` reads that document. So a text that quotes it finds its pair, and a name that only stands alone once the folder
before it is gone (``/srv/data/A1``) is seen as one.
A place in such a set is spelled with the set's own keys, so it is told only where
those are (``named``). **As a page takes a drawing:** the titles are chosen first and the paths cut last, so no title brings one back.
A record stored before its user was restricted was told of with its paths in it: :func:`withheld_as_shown`.
"""
from __future__ import annotations

import json
from typing import Any, Callable, Dict, List, NamedTuple

from annzarro.agent.describe import label
from annzarro.server import path_display

from . import datasets, proposal_form as form, told

MAX_PLACES = 10              # chosen: the places named one by one
PLACE_CHARS = 300            # chosen: a place is told up to here
CUT = "A path was left out of this text, because this user is not shown where their data lies."
KEY_LEFT = "A key here names a folder this user is not shown. Write the set without it."
TEXT_LEFT = "This text still names a folder this user is not shown after the path was left out. Write it without paths."
SET_LEFT = "The set names a folder this user is not shown. Write it without paths."


class PathLeft(Exception):
    """A path that cannot be left out. ``where`` is the place in the set (for a key, the object that holds it), never the path."""

    def __init__(self, message, where):
        super().__init__(message)
        self.message, self.where = message, where


class Shown(NamedTuple):
    document: Any
    texts: Dict[str, str]
    cut: List[tuple]         # where a value was cut, for :func:`cut_findings`


def _strings(value, where=None, out=None) -> list:
    """``[(where, is a key, string)]`` in the document's order, an object's keys before its values. ``where`` of a key is its object. A
    place is ``(the place that holds it, key or number)`` and is spelled only when it is told (:func:`_spelled`): spelled for every
    string, a long key would be copied once for each value below it."""
    out = [] if out is None else out
    if isinstance(value, str):
        out.append((where, False, value))
    elif isinstance(value, dict):
        out.extend((where, True, key) for key in value)
        for key, held in value.items():
            _strings(held, (where, str(key)), out)
    elif isinstance(value, (list, tuple)):
        for n, held in enumerate(value):
            _strings(held, (where, n), out)
    return out


def _spelled(where) -> str:
    """``set.view.subset.where[0].value``."""
    steps = []
    while where is not None:
        where, step = where
        steps.append(f"[{step}]" if isinstance(step, int) else f".{step[:PLACE_CHARS]}")
    return label("".join(reversed(steps)).lstrip("."), PLACE_CHARS)


def _hidden(user_name, strings) -> list:
    """Each of ``strings`` as the user is shown it: one pass of ``path_display.hide``, as over a reply that holds them all."""
    return json.loads(path_display.hide(json.dumps(strings), user_name))


def _with_values(value, made):
    """``value`` with its string values replaced by the next ones of the iterator ``made``."""
    if isinstance(value, str):
        return next(made)
    if isinstance(value, dict):
        return {key: _with_values(held, made) for key, held in value.items()}
    if isinstance(value, (list, tuple)):
        return [_with_values(held, made) for held in value]
    return value


def _refuse_left(user_name, document, texts):
    found = _strings({**texts, "set": document})
    for (where, is_key, text), shown in zip(found, _hidden(user_name, [text for _, _, text in found])):
        if text != shown:
            raise PathLeft(KEY_LEFT if is_key else TEXT_LEFT, _spelled(where))
    raise PathLeft(SET_LEFT, "set")


def as_shown(user_name, document, make: Callable[[Any, Dict[str, str]], Any], **texts) -> Shown:
    """``make(document, texts)`` as the page of ``user_name`` receives it, the texts, and the places that were cut. For a user who is
    shown server paths nothing is cut. ``make`` may raise; so may ``proposal_form.canonical`` (a number that is not JSON)."""
    if not datasets.restricted(user_name):
        return Shown(make(document, texts), texts, [])
    given = {**texts, "set": document}
    values = [(where, text) for where, is_key, text in _strings(given) if not is_key]
    hidden = _hidden(user_name, [text for _, text in values])
    cut = [where for (where, text), shown in zip(values, hidden) if text != shown]
    given = _with_values(given, iter(hidden))
    document = make(given.pop("set"), given)
    for text in (form.canonical(document), *given.values()):
        if path_display.hide(text, user_name) != text:
            _refuse_left(user_name, document, given)
    return Shown(document, given, cut)


def withheld_as_shown(user_name, document, withheld) -> dict:
    """``withheld`` (``told.make``) of a ``document`` that was stored before ``user_name`` was restricted, for the document as their page
    gets it now. A string that loses a path now is no longer one the pairs know, so it is told as a title left out, whole: neither what
    remains of it nor how it was told before is looked at again. Without such a string ``withheld`` is returned as it is."""
    from annzarro.agent.plotspec.redact import document_strings
    if not withheld or not datasets.restricted(user_name):
        return withheld
    strings = document_strings(document)
    cut = {text: shown for text, shown in zip(strings, _hidden(user_name, strings)) if text != shown}
    if not cut:
        return withheld
    lost = {text: told.NO_TITLE for both in cut.items() for text in both if text.strip()}
    titles = {panel: told.NO_TITLE for panel, title in told.panel_texts(document) if title in cut}
    return {"pairs": {**withheld.get("pairs", {}), **lost}, "titles": {**withheld.get("titles", {}), **titles}}


def _in_the_set(where) -> bool:
    while where[0] is not None:
        where = where[0]
    return where[1] == "set"


def cut_findings(cut, named) -> list:
    """What the agent is told of the places that were cut: each one, at most ``MAX_PLACES``. Where the set's own keys are not told
    (``named`` False: a stored set, Values off), its places are one, ``set``, with their number."""
    from annzarro.agent.check import finding
    inside = [] if named else [where for where in cut if _in_the_set(where)]
    if inside:
        return cut_findings([where for where in cut if not _in_the_set(where)], True) + [
            finding("warning", "path_left_out", f"A path was left out of {len(inside)} of the set's texts, because this user is not shown where "
                                                "their data lies.", path="set")]
    out = [finding("warning", "path_left_out", CUT, path=_spelled(where)) for where in cut[:MAX_PLACES]]
    if len(cut) > MAX_PLACES:
        out.append(finding("warning", "path_left_out", f"A path was left out of {len(cut) - MAX_PLACES} more texts."))
    return out


def left_finding(error: PathLeft, named) -> dict:
    """``named`` as in :func:`cut_findings`."""
    from annzarro.agent.check import finding
    where = error.where if named or not error.where.startswith("set.") else "set"
    return finding("error", "path_left", error.message, path=where)
