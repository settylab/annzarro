"""The words of a page, as an agent is told them. A page that draws or applies a stored set without Values writes its own text about a panel
(``Panel <id> has no plot``, ``No cells pass '<title>'``, a notice, a message) and the id or title it writes is the set's own: the plot's, and
the one of every other panel the page can quote (a closed table a plot filters by, a grouping or a signature a notice names). Every such text
goes through ONE function made here, which puts the form the agent was given in place of each raw id and raw title of EVERY panel of the set."""
from __future__ import annotations

import re

#: a title shorter than this is not replaced as a word of its own (it would rewrite ordinary words) but only BETWEEN DELIMITERS: where the page
#: writes it quoted (``'A1'``), or bare the way its templates write a title (``12 are not in A1``, ``'A1, Types'``, ``'A1 · rank'``): the text
#: before it is the start, a space or a quote or an opening bracket, and the text after it is the end, a quote, a comma, a stop, a closing bracket
#: or a middle dot (spaces allowed before that dot). Chosen: any other neighbour is a letter or digit of a longer word, which is left alone.
#: A title that is also an English word ("a") is then rewritten where it ends a phrase: the safe side, since what replaces it is what the agent is told.
#: An id is always long enough.
MIN_TITLE = 4
#: ends a string that was stored shorter than the page wrote it (:func:`kept`). A character no label holds, so cleaning removes it.
CUT = "\x00"
_SHORT = r"(?<![^\s'\"(\[])%s(?=$|[\s]*·|[\s]*$|['\",.;:)\]])"


def kept(text, limit) -> str:
    """``text`` as it is stored to be told later: whole, or its first ``limit`` characters marked :data:`CUT`."""
    return text if len(text) <= limit else text[:limit] + CUT


def drop_cut(value):
    """``value`` (a string, or lists and dicts of them) for an agent without Values: a string marked :data:`CUT` is dropped whole, never in part,
    because a title that the cut divided is no longer found by :func:`replacer` (a marked key drops its entry)."""
    if isinstance(value, str):
        return "" if value.endswith(CUT) else value
    if isinstance(value, list):
        return [drop_cut(v) for v in value]
    if isinstance(value, dict):
        return {k: drop_cut(v) for k, v in value.items() if not (isinstance(k, str) and k.endswith(CUT))}
    return value


def replacer(pairs):
    """A function over any text value (a string, or a list or dict holding strings, keys included) that replaces each ``raw`` of ``pairs``
    (``[(raw, told, is_title)]``) by its ``told``, the longest first; the first ``told`` given for a ``raw`` is the one used. None for no pairs."""
    kept = {}
    for raw, told, title in pairs:
        if isinstance(raw, str) and raw and isinstance(told, str) and raw != told:
            kept.setdefault(raw, (told, bool(title)))
    own = sorted(((raw, told, title) for raw, (told, title) in kept.items()), key=lambda item: -len(item[0]))
    if not own:
        return None
    short = {raw: re.compile(_SHORT % re.escape(raw)) for raw, _, title in own if title and len(raw) < MIN_TITLE}

    def one(text):
        for raw, told, title in own:
            if raw in short:
                text = short[raw].sub(lambda _m, told=told: told, text)
            else:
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


def panel_texts(document) -> list:
    """``[(id, whole title)]`` of every panel the document holds, as the page reads them: the open tiles in layout order, then the closed ones.
    The title is the WHOLE title, as the set holds it (None for none): the page quotes it whole."""
    from annzarro.agent import layout_form
    view = document.get("view") if isinstance(document, dict) else None
    layout = view.get("layout") if isinstance(view, dict) and isinstance(view.get("layout"), dict) else {}
    configs = layout.get("panelConfigs")
    if not isinstance(configs, dict):
        configs = document.get("panelConfigs") if isinstance(document, dict) and isinstance(document.get("panelConfigs"), dict) else {}
    out = []
    for panel_id in dict.fromkeys(layout_form.tile_ids(layout.get("hierarchy")) + list(configs)):
        config = configs.get(panel_id) if isinstance(configs.get(panel_id), dict) else {}
        title = config.get("title")
        if title is None and isinstance(config.get("config"), dict):          # the pre-0.4 form
            title = config["config"].get("title")
        out.append((panel_id, title))
    return out


def of_document(document, shown) -> tuple:
    """``(texts, titles)`` for a stored set read without Values (``shown``: ``CheckResult.shown``, the redaction of one value):
    ``texts``, ``[[raw, told, is_title]]`` for each id and WHOLE title of every panel of the set that the redaction rewrites (the id in the
    one form of an id, ``check.shown_panel``; both cut at 100 characters as an agent is given them, after the redaction); ``titles``,
    ``{panel id: whole title as shown}`` for the titles the page is to draw."""
    from annzarro.agent.check import shown_panel
    from annzarro.agent.describe import label
    texts, titles = [], {}
    for panel_id, title in panel_texts(document):
        if isinstance(panel_id, str):
            told = label(shown_panel(panel_id, shown), 100)
            if told != panel_id:
                texts.append([panel_id, told, False])
        if isinstance(title, str) and title:
            whole = shown(title)
            if whole != title:
                texts.append([title, label(whole, 100), True])
                titles[panel_id] = whole
    return texts, titles


def shown_of(config, user_name, dataset, document):
    """The redaction of one value (``CheckResult.shown``) of a stored ``document`` of ``dataset`` (the name the grant holds) as it is made without
    Values, asked again at read time for a set whose Values were on when it was asked and are off now. None when it cannot be made (the dataset or
    the document cannot be read, or the user may no longer read it): the caller then withholds the whole answer rather than tell nothing."""
    from annzarro.agent import check
    from . import datasets
    real = datasets.resolve(config, user_name, dataset)
    if real is None or not isinstance(document, dict):
        return None
    try:
        return check.stored_redaction(real, document)
    except Exception:          # the dataset's own words are not passed on
        return None
