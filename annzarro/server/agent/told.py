"""What an agent is told of a STORED drawing or proposal: as it is, or withheld (Values off).

A set the dataset stores can hold cell names and text its maker wrote. Without Values an agent is told neither. This module is the one place
that decides it, in three steps that never mix:

* **made once** (:func:`make`), when the drawing or proposal is stored, whether or not Values are on: ``pairs``, each string of the document
  that the redaction rewrites with what it makes of it, from the dataset's names of that moment. The dataset is not read again;
* **applied once** (:func:`teller`, :func:`record`), when the page's words arrive: the page's record is stored as it is and withheld, each cleaned
  and cut after the telling, so a cut never divides a name;
* **chosen at each answer** (:func:`choose`), from the grant and the setting as they are now: :data:`RAW`, :data:`WITHHELD`, or :data:`NOTHING`
  for a stored set that has no withheld form (one made by an earlier version, or whose form could not be made)."""
from __future__ import annotations

import bisect
import html
import json
import logging
import re
import unicodedata
from typing import NamedTuple

from annzarro.agent.describe import cut_paths, label, plain_label

from . import datasets, store, view_form

logger = logging.getLogger(__name__)

RAW, WITHHELD, NOTHING = "raw", "withheld", "nothing"
LEFT_OUT = "A long text was left out."
NO_FORM = "Values are off, and this record has no form that can be told without them: its names, texts and recipe are left out."
NO_TITLE = "<title left out>"

MIN_TITLE = 4                # a shorter string is told only between delimiters: anywhere else it would rewrite ordinary words
MAX_TEXT = 4000              # chosen: characters of one text of a page; a longer one is left out, whole
MAX_TOLD = 256 * 1024        # chosen: characters of all the texts of one record; what comes after is left out
MAX_CUT = 300                # chosen: how far before an ellipsis the start of a shortened name is looked for
MAX_DOTS = 20                # chosen: ellipses in one text; a text with more is left out

#: The words AnnZarro's own sentences are made of (chosen). One of them, or a number, is told only where the page quotes it: the page writes
#: ``3 of 9 cells`` whatever the set's titles are, so the word tells nothing there.
PAGE_WORDS = frozenset(
    "a all an and any applied apply are as at be but by can cannot cell cells close closed color colour column columns coverage data dataset "
    "drawn drew filter filtered focused for from gene genes group groups has have hidden hide in is it its layer legend level levels missing "
    "more no none not of off on one only open or out over panel panels plot plots point points row rows score selected set show showing shown "
    "so some subset table tables that the their them there this to total turned under unit units value values view was were which with yet you".split())
#: What the page writes in a field that is no text: states, reasons, roles, levels, kinds, units (app/headless*.js, utils/coverage.js). Kept always.
WORDS = frozenset(
    "ready error missing pending question refused nodata failed empty filtered unavailable unfocused capped outside sampled unreported restricts "
    "describes warning notice info source tag gap memory focus large normal cells genes values unit kind state stale waiting updating computing "
    "loading idle building estimating unresolved deleted gone cycle unusable table-unresolved table-empty".split()) | {"no-data", "layer units"}
_WORD = re.compile(r"[a-z]+(?:-[a-z]+)*")           # another word of the page's code; kept unless the set holds it
_NUMBER = re.compile(r"[+-]?(?:\d[\d,]*\.?\d*|\.\d+)(?:[eE][+-]?\d+)?%?")
_VERSION = re.compile(r"\d+(?:\.\w+){1,4}")
#: The fields that are sentences. Every other string is a word of the page's, or it is dropped.
TEXTS = frozenset({"message", "reason", "why", "text", "headline", "lines", "detail", "browser"})
KEYS = frozenset(view_form.RECORD_KEYS + view_form.COVERAGE_KEYS + view_form.GAP_KEYS + view_form.NOTICE_KEYS).union(
    {"why", "browser", "annzarro", "drawn"}, *view_form.FACT_KEYS.values())

_LABEL = re.compile(r"<cell name>|<free text \d+>")
_DOTS = re.compile(r"…|\.\.\.")
_OPEN = ("'", '"', "`", "‘", "“", "«", "&#39;", "&#x27;", "&quot;")
_CLOSE = ("'", '"', "`", "’", "”", "»", "&#39;", "&#x27;", "&quot;")
_PHRASE_END = re.compile(r"\s*·|\s*$|[,.;:)\]]")     # how the page's templates go on after a bare title
_DROP = object()

_SENTENCE = r"^|: |\. |-- |· "            # where a sentence begins, in a text the page joins with these
_WHOLE = r"(?![^\W_])"                    # the string ends there, and not inside a longer word
_ENDS = r"\s*(?:$|·|[.,;:)])"
#: The page's sentences that write a string of the set bare: what stands right before it, and right after. There it stands for that string whatever it is, a
#: word, a number or a single letter. (plotspec/test_told_bare_names.py holds each sentence with the page's code that makes it.)
_BARE = tuple((re.compile(before), re.compile(after)) for before, after in (
    (r"focused cell ", _WHOLE), (_SENTENCE, r" is not among the cells shown"),                                         # plot-update.js, main.js, notice-rules.js
    (r"\b(?:obs|var|obsm|varm|obsp|varp|layers?|uns)\.|\b(?:obsp|varp)/|\blayer ", _WHOLE),                                # `obs.leiden`
    (r"\bgene ", r" is not in this dataset"), (r" in obsp\.[^:]* for ", _ENDS),   # core/obsp_row.py, large-plot.js
    (r"\b(?:grouping|gene score|cell table) ", r": "),                                                                  # the titleOf of each source
    (r" without a value for | log-spaced bin of | outside the range of |^outside the range of |^without a value for ", _ENDS),
    (r"\blevels? of ", r" (?:left out|is ticked|are ticked)"),                                                          # vocabulary-binning.js, level-limit-words.js
    (r"\bOrder: (?:clustered within )?", r"$|, reversed"), (r"\bNot clustered: ", r" has [\d,.]+ rows"), (r"\bWaiting for ", r" to finish"),
    (_SENTENCE + r"|\bColor by ", r" has [\d,.]+ (?:levels?\b|bins;)| is stored by cell| × [^×]{1,200} is [\d,.]+ × |: [\d,.]+ cells · rest: "),
    (r" × ", r" is [\d,.]+ × "), (r"\bPanel ", r" (?:is not a closed panel|has no plot)")))
#: ``layer.counts.GENE``, ``obsp.distances.CELL``: in a slot indexed by names one stands after any later dot (``obsm.X_umap.0`` has a number of its own there)
_DOTTED = re.compile(r"\b(?:obsp|varp|layers?)\.[^:]*")
_AFTER_A_DOT = re.compile(_WHOLE)


# ---- the choice ------------------------------------------------------------------------------------------------------------------

class Choice(NamedTuple):
    """What one answer may tell. ``choice``: the texts of the set, :data:`RAW`, :data:`WITHHELD` or :data:`NOTHING`. ``values``: Values are on, so
    an SVG may be read, which carries exact coordinates, and every number of the page's is told (else :func:`filtered` and :func:`left_out`)."""
    choice: str
    values: bool


def choose(config, held) -> Choice:
    """How an answer tells ``held`` (a stored drawing or proposal) NOW. The grant is read here and nowhere else, so ask once for an answer and pass
    it on: a second question could be answered otherwise, and one answer would mix two states. The agent's own set is told as it is; its SVG, and the
    number of cells or genes a condition in it leaves, belong to the data and need Values all the same."""
    grant = store.read(config)["grants"].get(held["grant"])
    values = grant is not None and datasets.values_allowed(config, grant, held["dataset"])
    return Choice(RAW if values else strictest(held), values)


def strictest(held) -> str:
    """The choice for ``held`` while Values are off."""
    return RAW if held.get("stored") is False else WITHHELD if held.get("withheld") else NOTHING


# ---- the numbers of a set with a condition ---------------------------------------------------------------------------------------------

#: The keys, at any depth of a set, that choose cells or genes by a value: the subset's and a table's filter, a table's search, a factor's levels and
#: bins, the members of a set, what a Cell Plot or Gene Plot hides outside its colour limits, the smallest group kept, groups turned
#: off and legend entries hidden (``visible`` of a grouping too: :func:`has_condition`). A number of cells to draw (``n``) is no condition.
CONDITIONS = frozenset({"where", "criteria", "searchText", "filteredCells", "filteredGenes", "subsettedGenes", "levels", "ticked", "unticked",
                        "member", "binning", "hideOutliers", "small", "minSize", "off", "hiddenLevels"})
_COUNTED = re.compile(r"(?<![^\W\d])\d")         # a number of a sentence, and not the digit of a name (CD8A)


def has_condition(document) -> bool:
    """Whether a set, or a view, holds one of :data:`CONDITIONS` that is not empty."""
    todo = [document]
    while todo:
        value = todo.pop()
        if isinstance(value, dict):
            if any(value.get(key) for key in CONDITIONS) or value.get("visible") and isinstance(value["visible"], dict):      # a section's is true or false
                return True
            todo.extend(value.values())
        elif isinstance(value, list):
            todo.extend(value)
    return False


def filtered(held) -> bool:
    """Whether the stored drawing or proposal has a condition; a record without the mark counts as one."""
    return held.get("filtered", True)


def left_out(report) -> bool:
    """Whether a page's report of a panel may count what a condition left out that :data:`CONDITIONS` does not know: fewer are shown than there are, for
    any reason but a sample of the cells, or the page does not say how many. It stands beside the list of keys: there the numbers are held back
    whether something is left out or not, which this cannot do."""
    coverage = report.get("coverage")
    if not isinstance(coverage, dict) or not isinstance(coverage.get("shown"), (int, float)):
        return True
    gaps = [g for g in coverage.get("gaps") or [] if isinstance(g, dict)]
    return any(g.get("reason") not in ("outside", "sampled") for g in gaps) or coverage["shown"] + sum(g.get("count") or 0 for g in gaps) != coverage.get("total")


def without_numbers(value, key=""):
    """What a page reports of a plot without its numbers and without each sentence that holds one; states, reasons and kinds stay."""
    if isinstance(value, dict):
        made = ((k, without_numbers(v, k)) for k, v in value.items())
        return {k: v for k, v in made if v is not _DROP}
    if isinstance(value, list):
        return [v for v in (without_numbers(x, key) for x in value) if v is not _DROP]
    if isinstance(value, str) and key in TEXTS:
        return "" if _COUNTED.search(_LABEL.sub("", value)) else value          # `<free text 1>` stands for a name
    return _DROP if isinstance(value, (int, float)) and not isinstance(value, bool) else value


HELD_BACK = "shown"         # in place of every state that is no failure: no page writes it, so it also says that the states were held back


def shown_or_failed(panels):
    """The page's records of the panels as ``shown`` or ``failed`` alone. Whether a condition leaves anything is an answer of the data, and a set applied
    without a press can ask it again and again: its state, its notices and what is missing are not told. ``None`` where the page said nothing."""
    return panels and {k: v and {"state": "failed" if v.get("state") == "error" else HELD_BACK} for k, v in panels.items()}


def subset_not_applied(record) -> bool:
    """Whether the drawing shows other cells than the set asked for. The comparison is the shared one (``filter_intent.same_subset``: the
    server's own canonical form of what the set wrote), never a raw compare of the two."""
    from annzarro.agent.filter_intent import same_subset
    if not isinstance(record, dict) or not isinstance(record.get("requested"), dict):
        return False
    return not same_subset(record["requested"], record.get("applied"))


# ---- made when the record is stored ------------------------------------------------------------------------------------------------

def redaction(checked):
    """The redaction of one value of the set ``checked`` (a ``CheckResult``), or None: the set is the agent's own, or it cannot be made."""
    if not checked.stored:
        return None
    from annzarro.agent.check import stored_redaction
    try:
        return stored_redaction(checked)
    except Exception:
        logger.exception("the withheld form of a stored set could not be made")
        return None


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


def make(document, shown, ids=None) -> dict:
    """``{"pairs", "titles"}`` of a stored ``document`` under ``shown`` (:func:`redaction`). ``pairs``, ``{string: as told}``: every string of the
    document, key or value, that the redaction rewrites, and each name it found inside one (a page can quote that alone). A panel id has its one form
    (``check.shown_panel``), or the one ``ids`` gives. ``titles``, ``{panel id: whole title as told}``: what the page is to draw."""
    from annzarro.agent.check import shown_panel
    from annzarro.agent.plotspec.redact import document_strings
    pairs, titles = dict(ids or {}), {}
    for panel_id, title in panel_texts(document):
        if isinstance(panel_id, str):
            pairs.setdefault(panel_id, shown_panel(panel_id, shown))
            if title and shown(title) != title:
                titles[panel_id] = shown(title)
    for text in document_strings(document):
        pairs.setdefault(text, shown(text))
        pairs.setdefault(cut_paths(text), shown(text))              # and as it stands in a sentence of the page whose paths were cut first
    for name, said in getattr(shown, "entries", {}).items():
        pairs.setdefault(name, said)
    return {"pairs": {raw: label(said, 100) for raw, said in pairs.items() if raw and said != raw}, "titles": titles}


# ---- applied when the page's words arrive ------------------------------------------------------------------------------------------

def _written(raw) -> list:
    """The ways a page can write ``raw``: as it is, on one line, escaped for HTML or JSON, in either Unicode form."""
    if raw.isascii() and raw.isprintable() and raw == " ".join(raw.split(" ")).strip() and "  " not in raw and not set(raw) & set("&<>\"'\\"):
        return [raw]
    escaped = html.escape(raw)
    forms = [raw, plain_label(raw, len(raw) + 1), " ".join(raw.split()), escaped, escaped.replace("&#x27;", "&#39;"), html.escape(raw, quote=False),
             json.dumps(raw)[1:-1], json.dumps(raw, ensure_ascii=False)[1:-1], unicodedata.normalize("NFC", raw), unicodedata.normalize("NFD", raw)]
    return [form for form in dict.fromkeys(forms) if form]


def _plain(raw) -> bool:
    return raw.lower() in PAGE_WORDS or _NUMBER.fullmatch(raw) is not None


def _quoted(text, i, j) -> bool:
    """Whether ``text[i:j]`` is quoted, alone or as the first or last of what is quoted (``'A1, Types'``, ``'A1 · rank'``)."""
    before, opened, closed = text[max(0, i - 6):i], text.endswith(_OPEN, 0, i), text.startswith(_CLOSE, j)
    return opened and (closed or text.startswith((",", " ·"), j)) or closed and before.endswith((", ", "· "))


def _bare(text) -> dict:
    """``{place: [what has to follow]}``: where ``text`` writes a string of the set bare, by :data:`_BARE` and :data:`_DOTTED`."""
    out = {}
    for before, after in _BARE:
        for found in before.finditer(text):
            out.setdefault(found.end(), []).append(after)
    for found in _DOTTED.finditer(text):
        for k in range(found.start(), found.end()):
            if text[k] == ".":
                out.setdefault(k + 1, []).append(_AFTER_A_DOT)
    return out


def _stands(text, i, j, bare) -> bool:
    """Whether ``text[i:j]``, a string of the set, stands for that string there and not for a word or a number of the page's own. ``bare``: :func:`_bare`."""
    raw = text[i:j]
    if any(after.match(text, j) for after in bare.get(i, ())):
        return True
    if _plain(raw):
        return _quoted(text, i, j)
    if len(raw) < MIN_TITLE:
        opened = i == 0 or text[i - 1].isspace() or text[i - 1] in "([" or text.endswith(_OPEN, 0, i)
        return opened and (text.startswith(_CLOSE, j) or _PHRASE_END.match(text, j) is not None)
    return not raw.isalpha() or not (text[i - 1:i].isalpha() or text[j:j + 1].isalpha())


class teller:
    """``say(text)``: ``text`` with each string of ``pairs`` as it is told, the longest first at every place, or :data:`LEFT_OUT` for one too long to
    go through. One for the texts of one record (:data:`MAX_TOLD`)."""

    def __init__(self, pairs):
        self.told = dict(pairs)
        for raw, said in pairs.items():
            for form in _written(raw):
                self.told.setdefault(form, said)
        sizes = {}
        for raw in self.told:
            sizes.setdefault(raw[:MIN_TITLE], set()).add(len(raw))
        self.sizes = {head: sorted(found, reverse=True) for head, found in sizes.items()}
        self.order = sorted(raw for raw in self.told if len(raw) > MIN_TITLE and not _plain(raw))
        self.room = MAX_TOLD

    def __call__(self, text) -> str:
        text = str(text or "")
        if not self.told or not text:
            return text
        if len(text) > min(MAX_TEXT, self.room) or len(_DOTS.findall(text)) > MAX_DOTS:
            return LEFT_OUT
        self.room -= len(text)
        cuts, bare, out, i = self._cuts(text), _bare(text), [], 0
        while i < len(text):
            kept = _LABEL.match(text, i)
            if kept:                           # told already (the page drew the told titles)
                end, said = kept.end(), kept.group()
            else:
                end, said = cuts.get(i) or self._at(text, i, bare)
            out.append(said)
            i = end
        return "".join(out)

    def _at(self, text, i, bare) -> tuple:
        for size in (*self.sizes.get(text[i:i + MIN_TITLE], ()), 3, 2, 1):
            raw = text[i:i + size]
            if raw in self.told and _stands(text, i, i + len(raw), bare):
                return i + len(raw), self.told[raw]
        return i + 1, text[i]

    def _cuts(self, text) -> dict:
        """``{start: (end, as told)}`` of each string the page shortened with an ellipsis, at its end or in its middle."""
        out = {}
        for dots in _DOTS.finditer(text):
            for i in range(max(0, dots.start() - MAX_CUT), dots.start() - MIN_TITLE + 1):
                if text[i - 1:i].isalnum():
                    continue
                part = text[i:dots.start()]
                k = bisect.bisect_left(self.order, part)
                if k < len(self.order) and self.order[k].startswith(part):
                    raw, end = self.order[k], dots.end()
                    tail = next((n for n in range(min(len(raw), 100), 1, -1) if len(text) >= end + n and raw.endswith(text[end:end + n])), 0)
                    out[i] = (end + tail, self.told[raw])
                    break
        return out


def record(value, say):
    """What a page reports of a plot, withheld: its sentences through ``say``, its numbers, and the words of its own vocabulary. A key or a word that
    is neither is dropped (a page could put a name there)."""
    made = _record(value, say, "", 0)
    return None if made is _DROP else made


def _record(value, say, key, depth):
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str):
        if key in TEXTS and not (key == "reason" and value in WORDS):
            return say(value)
        if value in WORDS or _WORD.fullmatch(value) and value not in say.told or key == "annzarro" and _VERSION.fullmatch(value):
            return value
        return "" if value == "" else _DROP
    if depth > 8:
        return _DROP
    if isinstance(value, list):
        return [made for made in (_record(v, say, key, depth + 1) for v in value[:view_form.MAX_NODES]) if made is not _DROP]
    if isinstance(value, dict):
        told = ((k, _record(v, say, k, depth + 1)) for k, v in value.items() if k in KEYS)
        return {k: made for k, made in told if made is not _DROP}
    return _DROP
