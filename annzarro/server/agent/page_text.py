"""What the page of a restricted user receives of an agent's document and texts.

No reply shows a restricted user a server path (``server/path_display.py``): the reply hook cuts every string of it, the keys of an object
too. A document cut on its way out would be another one than was checked and hashed, and a key could become one that only the user may set.
:func:`as_shown` is therefore the one place that decides what such a page gets, for a proposal, for the drawing it is compared with, for a
drawing's own document and for the texts beside them:

1. the paths are cut from string values, never from keys;
2. ``make`` (the lane's own cleaning, which drops the keys that are the user's) runs on what is left;
3. hiding the canonical text must then change nothing, or the set is refused (:class:`PathLeft`).

The caller takes the hash last, of what this returns.
"""
from __future__ import annotations

import json
from typing import Any, Callable, Dict, List, NamedTuple

from annzarro.agent.describe import label
from annzarro.server import path_display

from . import datasets, proposal_form as form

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


def cut_findings(cut) -> list:
    """What the agent is told of the places that were cut: each one, at most ``MAX_PLACES``."""
    from annzarro.agent.check import finding
    out = [finding("warning", "path_left_out", CUT, path=_spelled(where)) for where in cut[:MAX_PLACES]]
    if len(cut) > MAX_PLACES:
        out.append(finding("warning", "path_left_out", f"A path was left out of {len(cut) - MAX_PLACES} more texts."))
    return out


def left_finding(error: PathLeft) -> dict:
    from annzarro.agent.check import finding
    return finding("error", "path_left", error.message, path=error.where)
