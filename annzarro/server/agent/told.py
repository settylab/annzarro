"""The words of a page, as an agent is told them. A page that draws or applies a stored set without Values writes its own text about a plot
(``Panel <id> has no plot``, a notice, a message) and the id it writes is the set's own. Every such text goes through ONE function made here,
which puts the form the agent was given in place of each raw id and raw title of the request."""
from __future__ import annotations

#: a title shorter than this is not replaced (it would rewrite ordinary words); an id is always long enough
MIN_TITLE = 4


def replacer(pairs):
    """A function over any text value (a string, or a list or dict holding strings, keys included) that replaces each ``raw`` of ``pairs``
    (``[(raw, told, is_title)]``) by its ``told``, the longest first. None for no pairs."""
    own = sorted({(raw, told) for raw, told, title in pairs if isinstance(raw, str) and raw and raw != told and (not title or len(raw) >= MIN_TITLE)},
                 key=lambda pair: -len(pair[0]))
    if not own:
        return None

    def one(text):
        for raw, told in own:
            text = text.replace(raw, told)
        return text

    def walk(value):
        if isinstance(value, str):
            return one(value)
        if isinstance(value, list):
            return [walk(v) for v in value]
        if isinstance(value, dict):
            return {walk(k): walk(v) for k, v in value.items()}
        return value
    return walk


def of_panels(held, told) -> list:
    """The pairs of two parallel lists of plots, ``held`` (raw ``id`` and ``title``) and ``told`` (as the agent is given them)."""
    out = []
    for raw, seen in zip(held, told):
        out.append((raw.get("id"), seen.get("id"), False))
        out.append((raw.get("title"), seen.get("title"), True))
    return out
