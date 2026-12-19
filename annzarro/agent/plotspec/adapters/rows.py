"""Adapters of the rows family: the rules ``table.filter@2`` and ``cellgene.boxes@1``.

``table.filter@2``. A node's value is an int64 ndarray of DATASET row positions (the rows format of the specification). The reference
``table_rows(n_rows, columns, config)`` returns positions WITHIN THE TABLE it is given (0..n_rows-1, ascending); this adapter returns those
positions mapped through the rows the node was given: ``rows[table_rows(...)]``. The node's value is therefore the reference's result
exactly when the node has no incoming rows and the table is the whole dataset (the rows are 0..n-1), and otherwise the incoming rows
picked at the reference's positions. Two kinds of node use the rule:

* a Cell Table's ``filter`` node. Its inputs are ``column:*`` nodes, one for each column a condition means; each holds the column over the
  rows the table shows (a raw array of numbers or text, or a factor ``{"codes", "levels"}``, whose codes are read back to their levels).
  The step's ``conditions`` is the saved SearchBuilder configuration and its ``criteria`` the builder's record of the columns each condition
  means; this adapter looks for no column itself (``bound``). The table's columns are over the rows the table shows; the filter node has no rows
  input of its own, so its positions are dataset positions only when the table shows the whole dataset: when the specification's view holds a
  subset and the dataset size is not known to equal the columns' length, the value is None (a defect to mend where the graph is built: give the
  filter node the rows node as an input, and the positions are mapped);
* a plot's or a grouping's ``rows`` node (``conditions`` null, nothing to filter). Its value is the rows it was given (an int64 copy);
  with none given and the dataset size known (``spec["dataset"]["n_obs"]``, no subset active) it is 0..n-1, else None.

The rule's second version is the reference's: a date condition compares DAYS (a cell's leading ``YYYY-MM-DD``, the time part dropped), and
a criterion whose saved value is there and is not a list, on a column the table has and of a condition its type has, makes the page clear the
whole filter, so every row passes: the reference says so and this adapter maps that through. Where the adapter cannot tell which of the two
the page does, the value is None (never a number the page would not show). Every stop, each named in the script's
output: a criterion the record leaves undecided; one on a column of a grouping or a signature (the script holds the groups' ids, not the names
the page gives them, and the score of the signature's own method, not of the column's); a column some cell of which a number
detector of the page takes but the reference does not read as the same number (formatted numbers, numbers in tags, hex, binary or octal cells, spaces other
than ASCII ones; the detectors are emulated in one place, ``detects``, with JS ``Number`` and ``parseFloat`` as ``js_number`` and ``js_parse_float``); an impossible or
engine-dependent day (``2024-02-30``, ``1900-02-29``); an object column with a non-text cell. See ``_text_type``: the one rule of the type the
page gives a text column.

A column a condition names has the type the page gives it: ``az-num`` (``az-text``) for one with more than 10,000 distinct values and for a
numeric score column (a typed box for Equals and Not); a categorical score column is not computed (whether it lists its categories is the
provider's).

Not read, with the reason: ``search``, ``regex``, ``smart``, ``case_insensitive`` (the live search text is DataTables' own and not
computed by the reference); ``remove`` (a plot's use of the rows, not a change of them: a rows node keeps the rows either way; the export reads it where it
chooses the row input: a plot's rows node with ``remove`` false gives no rows to the nodes that read it, since the page draws the other points grey).

``cellgene.boxes@1``. The reference ``box_summary(values, whisker, bins, extremes)`` is the record of ONE box over its values. The
node's values are carried by an input of aspect ``values``: a 1-D array (one box, the result a record dict), a list or tuple of 1-D
arrays (one record for each, a list; a flat list of numbers is one box) or a dict from a level label to a 1-D array (a dict of records, in the dict's order). A Cell-Gene
panel's ``boxes`` node has today only the ``order`` input, which orders the levels and holds no per-group values, so such a node is
exported as pseudocode: what is missing is a node that holds the cells (or groups) of each box. ``mode``, ``boxes`` and ``cells`` of the
step say what the page draws (the kind of box and over which items), not the arithmetic of a record, and are not read; ``whisker``,
``bins`` and ``extremes``, when a step carries them (the registry names none), go to the reference, None meaning its default.
"""
import math
import re

import numpy as np

NEEDS = {
    "table.filter@2": (),
    "cellgene.boxes@1": ("values",),
}


def _base(aspect):
    return str(aspect).split(":")[0]


def _label(aspect):
    return str(aspect).split(":", 1)[1] if ":" in str(aspect) else ""


class CriterionStop(Exception):
    """A criterion of the filter whose column is not known, or not computed, here: the words say why."""


def bound(step, column):
    """``(columns, config)`` for ``table_rows``, so that each criterion finds exactly the columns the step's record names.

    ``step["criteria"]`` is the builder's record, one entry for each criterion (``path`` its place in the nested lists): ``bound`` to a type column
    and a cells column, ``skipped`` as the page skips it, or ``undecided``, which is a ``CriterionStop``. Nothing is looked up here by title or key:
    a criterion gets a title of its own, which its type column has first and its cells column last, and the key of the column its ``origData`` names
    (the saved value of a boolean column is translated by it). ``column(name)`` gives ``(cells, type)`` of the column node ``name``."""
    decisions = {tuple(d["path"]): d for d in step.get("criteria") or []}
    columns, made = [], {}

    def placed(names):
        if names not in made:
            title = "criterion column %d" % len(made)
            order = list(dict.fromkeys(names[:2]))
            extra = [n for n in names[2:] if n is not None and n not in order]
            keys = {name: "%s.%d" % (title, at) for at, name in enumerate(order + extra)}
            for name, key in keys.items():
                cells, kind = column(name)
                columns.append({"key": key, "title": title if name in order else key, "type": kind, "values": cells})
            made[names] = (title, keys.get(names[2]))
        return made[names]

    def criterion(node, path):
        decision = decisions.get(path) or {"is": "undecided", "why": "its column was not decided"}
        if decision["is"] == "undecided":
            raise CriterionStop("a condition is not computed: " + decision["why"])
        node = {k: v for k, v in node.items() if k not in ("data", "origData")}
        if decision["is"] == "skipped":
            return node
        title, key = placed((decision["type"], decision["cells"], decision.get("key")))
        return dict(node, data=title, **({} if key is None else {"origData": key}))

    def group(node, path):
        entries = node.get("criteria")
        if not isinstance(entries, list):
            return node
        return dict(node, criteria=[group(n, path + (i,)) if isinstance(n, dict) and ("logic" in n or "criteria" in n) and path + (i,) not in decisions
                                    else criterion(n, path + (i,)) for i, n in enumerate(entries)])
    config = step.get("conditions")
    return (columns, group(config, ())) if isinstance(config, dict) else (columns, config)


def _cell(v):
    if isinstance(v, (float, np.floating)) and v != v:
        return None
    if isinstance(v, np.generic):
        return v.item()
    return v


def _column_values(column):
    """The cells of a column as a list (None for a missing one) and the type the table gives it."""
    if isinstance(column, dict) and "codes" in column:
        levels = list(column["levels"])
        return [None if int(c) < 0 else levels[int(c)] for c in np.asarray(column["codes"])], "string"
    array = np.asarray(column)
    kind = array.dtype.kind
    cells = [_cell(v) for v in array.tolist()]
    if kind in "iuf":
        return cells, "num"
    return cells, "string"


#: The most distinct values a column lists for Equals (utils/categories.js VALUE_LIST_MAX); more and the page types the value in a box.
VALUE_LIST_MAX = 10000
#: The types of a column read from the dataset; any other type of a column key (``<type>_<key>_<column>``) is a source's score column.
_DATASET_TYPES = ("obs", "var", "obsm", "varm", "obsp", "varp", "layer")


#: DataTables' ``_re_date`` (the shapes it tries to read as a date), and the ISO shapes whose ``Date.parse`` is known to read in both engines the
#: gate runs (Chromium and WebKit): a real calendar day (``2024-02-30`` is a day in V8 and none in WebKit, so it is not known), a time of 00:00 to 23:59:59.
_DT_DATE = re.compile(r"[0-9]{2,4}[./-][0-9]{1,2}[./-][0-9]{1,2}(?:[T ][0-9]{1,2}[:.][0-9]{2}(?:[.:][0-9]{2})?)?", re.ASCII)
_ISO_DATE = re.compile(r"([0-9]{4})-([0-9]{2})-([0-9]{2})(?:[T ]([0-9]{2}):([0-9]{2})(?::([0-9]{2}))?)?", re.ASCII)
#: A cell the reference reads as the number the page would: ASCII digits, a decimal point, an exponent, ASCII spaces around (what ``float`` gives).
_NUMBER = re.compile(r"[ \t\n\r]*[+-]?(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE][+-]?[0-9]+)?[ \t\n\r]*", re.ASCII)

# What the vendored DataTables 1.13.4 (static/vendor/js/jquery.dataTables.min.js) does with a cell, in the minified source's own words. Its number
# detectors, in the order it runs them (``w.ext.type.detect``), with ``e`` the decimal mark ("." here) and ``h`` its test for an empty cell:
#     h=function(t){return!t||!0===t||"-"===t}
#     l(t,e,n){var a=typeof t,r="string"==a;return"number"==a||"bigint"==a||!!h(t)||(e&&r&&(t=G(t,e)),n&&r&&(t=t.replace(q,"")),!isNaN(parseFloat(t))&&isFinite(t))}
#     a(t,e,n){var a;return!!h(t)||(h(a=t)||"string"==typeof a)&&!!l(t.replace(V,""),e,n)||null}
#     [function(t,e){return l(t,e)?"num"+e:null}, <date>, function(t,e){return l(t,e,!0)?"num-fmt"+e:null},
#      function(t,e){return a(t,e)?"html-num"+e:null}, function(t,e){return a(t,e,!0)?"html-num-fmt"+e:null}, <html>]
# with the formatted-number characters ``q`` and the tag pattern ``V``:
#     q=/['\u00A0,$\u00A3\u20AC\u00A5%\u2009\u202F\u20BD\u20a9\u20BArfk\u0243\u039E]/gi        V=/<.*?>/g
# (the pound, euro and yen signs are written as escapes here: an exported script is ASCII)
# ``G`` only rewrites a decimal mark other than ".". So a cell is "number-like" when ``!isNaN(parseFloat(x)) && isFinite(x)`` holds for it as it is
# (num), with ``q`` removed (num-fmt), with tags removed (html-num) or with both removed (html-num-fmt); an empty or "-" tag-stripped cell passes at once.
_JS_SPACE = "\t\n\u000b\u000c\r \u00a0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000\ufeff"
_JS_DECIMAL = r"(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE][+-]?[0-9]+)?"
_JS_DECIMAL_OR_INFINITY = re.compile(r"[+-]?(?:Infinity|" + _JS_DECIMAL + r")", re.ASCII)
_JS_RADIX = {"x": (re.compile(r"0[xX][0-9a-fA-F]+", re.ASCII), 16), "b": (re.compile(r"0[bB][01]+", re.ASCII), 2), "o": (re.compile(r"0[oO][0-7]+", re.ASCII), 8)}
#: ``q`` without ``i``: JS ignores case by upper-casing, so U+0180 and U+03BE match and the Kelvin sign does not (Python's ``re.I`` would match it).
_FORMATTED = re.compile("['\u00a0,$\u00a3\u20ac\u00a5%\u2009\u202f\u20bd\u20a9\u20baRFKrfk\u0243\u0180\u039e\u03be]")
_TAG = re.compile("<[^\n\r\u2028\u2029]*?>")


def _js_value(token):
    """The float of a decimal token, ``Infinity`` included (Python's ``float`` reads ``1e999`` as inf, as JS does)."""
    sign = -1.0 if token.startswith("-") else 1.0
    body = token.lstrip("+-")
    return sign * math.inf if body == "Infinity" else float(token)


def js_number(text):
    """JS ``Number(text)`` of a string: spaces trimmed (``StrWhiteSpace``), empty is 0, ``Infinity``, ``0x``/``0b``/``0o`` without a sign, a decimal
    or exponent form, else NaN."""
    body = text.strip(_JS_SPACE)
    if not body:
        return 0.0
    if _JS_DECIMAL_OR_INFINITY.fullmatch(body):
        return _js_value(body)
    radix = _JS_RADIX.get(body[1:2].lower()) if body[:1] == "0" else None
    if radix and radix[0].fullmatch(body):
        try:
            return float(int(body[2:], radix[1]))
        except OverflowError:
            return math.inf
    return math.nan


def js_parse_float(text):
    """JS ``parseFloat(text)``: leading spaces trimmed, the longest decimal prefix (or ``Infinity``), else NaN; no radix forms."""
    m = _JS_DECIMAL_OR_INFINITY.match(text.lstrip(_JS_SPACE))
    return _js_value(m[0]) if m else math.nan


def _js_numeric(text, formatted):
    """DataTables' ``l(t, e, n)`` after its empty test: ``!isNaN(parseFloat(x)) && isFinite(x)``, ``x`` with ``q`` removed when ``formatted``."""
    x = _FORMATTED.sub("", text) if formatted else text
    return not math.isnan(js_parse_float(x)) and math.isfinite(js_number(x))


def _empty(text):
    return text == "" or text == "-"


def detects(text):
    """What the four number detectors answer for one cell of text, ``(num, num-fmt, html-num, html-num-fmt)``, as ``l`` and ``a`` above compute them."""
    def l(t, formatted):
        return _empty(t) or _js_numeric(t, formatted)

    def a(t, formatted):
        return _empty(t) or l(_TAG.sub("", t), formatted)
    return l(text, False), l(text, True), a(text, False), a(text, True)


def _number_like(text):
    """True when one of the four number detectors takes the cell of text."""
    return any(detects(text))


def _parses(text):
    m = _ISO_DATE.fullmatch(text)
    if not m:
        return False
    y, mo, d = int(m[1]), int(m[2]), int(m[3])
    leap = y % 4 == 0 and (y % 100 != 0 or y % 400 == 0)
    return 1 <= mo <= 12 and 1 <= d <= (29 if mo == 2 and leap else (31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)[mo - 1]) \
        and int(m[4] or 0) < 24 and int(m[5] or 0) < 60 and int(m[6] or 0) < 60


def _kind(text):
    """How DataTables' detectors take one cell of text: ``dash`` (``-`` counts as empty), ``date`` (fits ``_re_date``), ``num`` (the num detector takes
    it and the reference reads the same number), ``odd`` (a number detector takes it as something the reference does not read the same way: formatted,
    radix, tags, spaces of other kinds), or ``text`` (no number or date detector takes it; only the tag one can)."""
    if text == "-":
        return "dash"
    if _DT_DATE.fullmatch(text):
        return "date"
    if _number_like(text):
        return "num" if _NUMBER.fullmatch(text) and _js_numeric(text, False) else "odd"
    return "text"


def _text_type(cells):
    """The type DataTables 1.13.4 gives a column of text, as the vendored detectors take it (num, date, num-fmt, html-num, html-num-fmt, html), read in
    Chromium and WebKit (job 14297573; they agree on every shape named here), or None when it is not known. An empty cell (None or ``""``) passes
    the number and date detectors, so a column of empty cells is ``num``. A column of numbers (``"0"`` to ``"9"``) is ``num``. A column of ISO dates
    is ``date``. A column some cell of which no number or date detector takes is ``string``, or ``html`` when its last cell is empty or any cell
    holds a tag."""
    shown = [c for c in cells if not (c is None or c == "")]
    if not shown:
        return "num"
    if all(isinstance(c, bool) for c in shown):             # the page translates a boolean column to Yes and No and keeps it a string column
        return "string"
    if not all(isinstance(c, str) for c in shown):
        return None
    kinds = {_kind(c) for c in shown}
    last = cells[-1]
    if "text" not in kinds:
        if kinds == {"num"}:
            return "num"
        if kinds == {"date"}:
            return "date" if all(_parses(c) for c in shown) else None
        if kinds != {"date", "num"}:
            return None
    elif last == "-":
        return None
    return "html" if last is None or last == "" or any("<" in c for c in shown) else "string"


def _typed(key, cells, kind):
    """The type the page gives a column: ``az-text`` over VALUE_LIST_MAX distinct values, ``az-num`` for a numeric score column, the type read otherwise."""
    if key.split("_")[0] not in _DATASET_TYPES:
        return "az-num" if kind == "num" else None
    if len(set(cells)) > VALUE_LIST_MAX:
        return "az-num" if kind == "num" else "az-text"
    return _text_type(cells) if kind == "string" else kind


def _column_of(ctx, inputs, aspects):
    """``column(name)`` for ``bound`` from the node's inputs; a column that is not one of the dataset, or of a type that is not known, is a stop."""
    nodes = (ctx.get("spec") or {}).get("nodes") or {}
    given = {name: value for name, value, aspect in zip(ctx["node"].get("inputs") or [], inputs, aspects) if _base(aspect) == "column"}

    def column(name):
        slot = ((nodes.get(name) or {}).get("source") or {}).get("slot")
        if slot not in _DATASET_TYPES:                  # a grouping's groups (held by id here, not by name) or a score (by the signature's method)
            raise CriterionStop("a condition is not computed: it is on a column another panel makes")
        if given.get(name) is None:
            raise CriterionStop("a condition is not computed: its column has no value here")
        cells, kind = _column_values(given[name])
        kind = _typed(slot + "_", cells, kind)
        if kind is None:
            raise CriterionStop("a condition is not computed: the type the page gives its column is not known")
        return cells, kind
    return column


def _subset_active(spec):
    subset = ((spec or {}).get("view") or {}).get("subset")
    return isinstance(subset, dict) and isinstance(subset.get("rule"), str)


def table_filter(function, value, step, inputs, ctx):
    aspects = ctx["aspects"]
    at = ctx["row_input"]
    rows = None
    if at is not None:
        if inputs[at] is None:
            return None
        rows = np.asarray(inputs[at], dtype=np.int64)
    elif ctx.get("rows") is not None:                 # the rows its columns work on
        rows = np.asarray(ctx["rows"], dtype=np.int64)
    if any(v is None and _base(a) == "column" for v, a in zip(inputs, aspects)):
        return None
    try:
        columns, config = bound(step, _column_of(ctx, inputs, aspects))
    except CriterionStop as stop:
        ctx.get("quiet", []).append(str(stop))
        return None
    spec = ctx.get("spec") or {}
    n_obs = (spec.get("dataset") or {}).get("n_obs")
    if columns:
        n = len(columns[0]["values"])
    elif rows is not None:
        n = int(rows.size)
    elif isinstance(value, np.ndarray) and value.dtype.kind in "iu" and value.ndim == 1 and ctx["node"].get("source"):
        rows, n = value.astype(np.int64), int(value.size)
    elif isinstance(n_obs, int) and not _subset_active(spec):
        n = n_obs
    else:
        return None
    if rows is None:
        if _subset_active(spec) and n != n_obs:
            return None
        rows = np.arange(n, dtype=np.int64)
    elif rows.size != n:
        return None
    passing = function(n, columns, config)
    return rows[np.asarray(passing, dtype=np.int64)].astype(np.int64)


def _values_of(inputs, aspects):
    return next((v for v, a in zip(inputs, aspects) if _base(a) == "values"), None)


def cellgene_boxes(function, value, step, inputs, ctx):
    values = _values_of(inputs, ctx["aspects"])
    if values is None:
        return None
    options = {k: step[k] for k in ("whisker", "bins", "extremes") if step.get(k) is not None}
    if isinstance(values, dict):
        return {str(k): function(v, **options) for k, v in values.items()}
    if isinstance(values, (list, tuple)) and any(isinstance(v, (list, tuple, np.ndarray)) for v in values):
        return [function(v, **options) for v in values]
    return function(values, **options)


ADAPTERS = {
    "table.filter@2": table_filter,
    "cellgene.boxes@1": cellgene_boxes,
}
