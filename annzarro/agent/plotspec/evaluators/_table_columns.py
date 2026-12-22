"""The columns a Cell Table's filter tests: which ones each condition means (the builder's record, ``bound_columns``) and the type the page's
DataTables gives each (``column_type``), which decides the conditions it has and how its cells compare.

A type that is not known is None, never a guess: formatted numbers, numbers in tags, hex, binary or octal cells, spaces other than ASCII ones, a day
that the browsers read differently (``2024-02-30``), an object column with a non-text cell.
"""
import math
import re


class CriterionStop(Exception):
    """A criterion of the filter whose column is not known, or not computed, here: the words say why (letters and spaces)."""


def bound_columns(step, column):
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
            raise CriterionStop("a condition is not computed because " + decision["why"])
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


#: The most distinct values a column lists for Equals (utils/categories.js VALUE_LIST_MAX); more and the page types the value in a box.
VALUE_LIST_MAX = 10000
#: The types of a column read from the dataset; any other type is a score made by a panel.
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
# (the pound, euro and yen signs are written as escapes here)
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
    Chromium and WebKit (they agree on every shape named here), or None when it is not known. An empty cell (None or ``""``) passes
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


def column_type(slot, cells, kind):
    """The type the page gives a column of the type ``slot`` (``obs``, ``layer``, ``gene-score`` ...), None when it is not known: ``az-text`` over VALUE_LIST_MAX distinct values,
    ``az-num`` for a numeric score column, the type read otherwise."""
    if slot not in _DATASET_TYPES:
        return "az-num" if kind == "num" else None
    if len(set(cells) - (set() if kind == "num" else {None})) > VALUE_LIST_MAX:
        return "az-num" if kind == "num" else "az-text"
    return _text_type(cells) if kind == "string" else kind
