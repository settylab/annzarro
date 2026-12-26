"""Reference functions of the rows a table passes and of a box's record, and the swarm's sample: the definition in Python of what the
page computes (the rules ``table.filter`` and ``cellgene.boxes``) and of what the server draws (the sample, the rule ``swarm.sample``).

Plain values in, plain values out: lists, dicts and numpy arrays. Parameters written "chosen" are this module's own.

``table_rows`` (rule ``table.filter``). The conditions of a table's filter builder are DataTables SearchBuilder 1.4.2's, restored from
the saved configuration the way ``utils/search-builder.js`` and the vendored file do it. A row passes when the configuration's group
passes: AND needs every filled criterion and every group to pass; OR needs one filled criterion or filled group to pass, and passes
when nothing is filled; any other logic passes. The parts, each read from the code and held to the page by vectors:

* a criterion's column is the one whose key is its ``origData`` (the page's ``installRebuildByKey``). Where no column has that key (or its ``data``
  is no text) the file's ``rebuild`` and ``_populateValue`` look by the title, which the page's own run shows to be two lookups: the TYPE
  column is the FIRST column whose title is the criterion's ``data``; the DATA column (the cells tested) is the LAST one; a criterion that has no
  ``data`` at all (its ``origData`` is then not looked at), that finds no column, or whose condition the type column's type lacks, is not filled and is skipped;
* Equals and Not with the empty entry of a value list (the saved value ``['']``) ask Empty and Not Empty (``emptyEntryCondition``), unless the
  criterion's saved ``type`` is a typed box's or a date's; one that stays and is asked of a number column passes the cells that are empty (Not: the others);
* the type column's type, not the criterion's saved ``type``, picks the conditions (and the tag strip and the list of Equals): ``num``, ``html-num`` and ``az-num`` the number ones,
  ``num-fmt`` and ``html-num-fmt`` the formatted-number ones, ``date`` the date ones, every other type (``string``, ``html``, ``az-text``
  and any unknown one) the string ones; a cell has its tags stripped when ``html`` is in the type column's type (SearchBuilder) or in the data column's (DataTables' own filter text);
* a criterion is filled by the vendored ``isInputValid*`` of its condition. A typed box (every condition but Equals and Not of a column
  that lists its values) is filled when each value it needs is there and not empty (none for ``null``, two for ``between``, else one).
  Equals and Not of a column with a list (every type but ``az-text`` and ``az-num``) are a list of the column's values (the page's
  ``fastSelectInit``): the saved value is chosen in it when it is not empty (it is added when no row has it) or is empty and some cell is
  null or empty (that cell makes the option ``''``); Equals, and Not of a number column, are filled only then, which makes "celltype is
  empty" a filter; Not of a string column is filled whatever the list shows (``isInputValidInput`` reads inputs only), and tests the
  saved value, none saved being undefined;
* a date column's conditions with a date (everything but ``null`` and ``!null``) are the page's own (``utils/search-builder.js``
  ``plainDateConditions``): the date is typed as text, and a cell and a typed date are compared as DAYS. A cell's day is its leading
  ``YYYY-MM-DD`` (separators ``-``, ``/`` or ``.``, a time part dropped as written, no time zone), a typed day is exactly ``YYYY-MM-DD``,
  and either is a real day or none; a cell with no day matches none of them (Not included); a condition is filled only when every
  saved value it needs is a typed day. Equals is the same day, Before an earlier one, Between includes both days (bounds in either order);
* a cell reaches the condition as text: ``null`` is ``''``, a number as JavaScript writes it, a boolean column's cell ``Yes`` or ``No``
  (a boolean column is one of booleans and nulls: the page makes it a ``string`` column and translates saved conditions to ``Yes``/``No``),
  a line break a space. A number condition reads text with JavaScript's unary plus, and a cell with no number in it (no digit and no
  ``Infinity``: a null cell, a text) passes no comparison, Not included.
* a criterion on a column the table has, of a condition its type has, whose saved ``value`` is there and is not a list (null, a text) cannot be built: the build
  throws, the page clears the whole filter (``rebuildWithoutFilter``, named in a notice) and EVERY row passes, whatever else it asks.
Returns the passing row indices, ascending, as int64.

Left out: the live search text (a regular expression, the smart word match, case folding: DataTables' own, ``Ht`` in the vendored
core; the page's only decision is ``searchSmart(regex, smart) = smart and not regex``), DataTables' own preparation of a cell (decoding
of ``&`` entities, its type detection, the ``DataTables`` decimal and thousands marks, which the page leaves at ''), the array, moment
and luxon types (the page loads none), the order the rows are sorted in, and ``removeNonTableEntries`` (a plot's use of the rows).

``box_summary`` (rule ``cellgene.boxes``): the record of one box over the values it holds, as ``static/js/utils/box-summary.js``
``summarize`` and ``outliersOf`` and ``annzarro.core.group_boxes.summarize`` make it. It is the same function for a box over cells and
over groups (the values are what the box holds). Linear quantiles (numpy's, with its ``gamma >= 0.5`` form), Tukey whiskers (the lowest
value at or above ``q1 - whisker * IQR`` and the highest at or below ``q3 + whisker * IQR``, never inside the box; ``"range"`` the minimum
and maximum, the page's only), the population SD, numpy's histogram of the values from the minimum to the maximum (``min - 0.5`` to
``max + 0.5`` for one distinct value), the lowest and highest ``extremes`` values, and the outliers drawn (the kept extremes beyond the
whiskers, lowest first) and not drawn. Over every cell, never a sample. Chosen: ``whisker=1.5``, ``bins=256``, ``extremes=20`` are the
page's and the core's defaults.

``swarm_sample`` (the rule ``swarm.sample``): a LINE-FOR-LINE COPY of ``annzarro.core.group_boxes_points.sample`` (lines 79-83), so its test guards
against drift between the two and is NOT independent evidence of what the server draws: the positions of ``min(limit, n)`` cells drawn without
replacement by ``numpy.random.default_rng([seed, crc32(key)])`` (a group no larger than ``limit`` is sent whole, in a seeded random
order), and their dataset rows.
"""
import math
import re
import zlib
from decimal import Decimal

import numpy as np

from . import rule

# ---------------------------------------------------------------------------------------------------------------------------
# JavaScript's reading and writing of numbers: what a cell becomes on its way to a condition
# ---------------------------------------------------------------------------------------------------------------------------

#: What JavaScript's ``String.prototype.trim`` and the number reading of a string strip (WhiteSpace and LineTerminator).
_JS_SPACE = "\t\n\v\f\r \u00a0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000\ufeff"
_DECIMAL = re.compile(r"[+-]?(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE][+-]?[0-9]+)?", re.ASCII)
_HEX, _BINARY, _OCTAL = (re.compile(p, re.ASCII) for p in (r"0[xX][0-9a-fA-F]+", r"0[bB][01]+", r"0[oO][0-7]+"))
_TAGS = re.compile(r"<[^>]+>")
_NEWLINES = re.compile("[\r\n\u2028]")
_NOT_NUMBER_PART = re.compile(r"(?!^-)[^0-9.]")


def js_number_string(x):
    """``String(x)`` of a JavaScript number: shortest digits, decimal from 1e-6 up to 1e21, else an exponent (``1e+21``, ``1.5e-7``)."""
    x = float(x)
    if math.isnan(x):
        return "NaN"
    if math.isinf(x):
        return "Infinity" if x > 0 else "-Infinity"
    if x == 0:
        return "0"
    sign = "-" if x < 0 else ""
    d = Decimal(repr(abs(x)))
    digits = list(d.as_tuple().digits)
    point = d.as_tuple().exponent + len(digits)          # the value is 0.DIGITS * 10 ** point
    while len(digits) > 1 and digits[-1] == 0:
        digits.pop()
    k, text = len(digits), "".join(str(c) for c in digits)
    if k <= point <= 21:
        return sign + text + "0" * (point - k)
    if 0 < point <= 21:
        return sign + text[:point] + "." + text[point:]
    if -6 < point <= 0:
        return sign + "0." + "0" * (-point) + text
    e = point - 1
    mantissa = text if k == 1 else text[0] + "." + text[1:]
    return f"{sign}{mantissa}e{'+' if e >= 0 else '-'}{abs(e)}"


def js_to_number(text):
    """``+text`` of a JavaScript string: NaN where it is not a number, 0 for an empty or blank one, hex, binary and octal with their prefix."""
    t = text.strip(_JS_SPACE)
    if t == "":
        return 0.0
    for pattern, base in ((_HEX, 16), (_BINARY, 2), (_OCTAL, 8)):
        if pattern.fullmatch(t):
            try:
                return float(int(t, base))
            except OverflowError:
                return math.inf
    if t in ("Infinity", "+Infinity"):
        return math.inf
    if t == "-Infinity":
        return -math.inf
    if _DECIMAL.fullmatch(t):
        return float(t)
    return math.nan


_THOUSANDS = re.compile("[%s]*[+-]?[0-9]{1,3}(,[0-9]{3})+([.][0-9]*)?[%s]*" % (_JS_SPACE, _JS_SPACE))


def number_of(text):
    """The number the page takes a text for, NaN when not all of it is one (array-stats.js ``numberOf``): ``Number(text)``, thousands commas allowed,
    and a blank text is none."""
    if not text.strip(_JS_SPACE):
        return math.nan
    return js_to_number(text.replace(",", "") if _THOUSANDS.fullmatch(text) else text)


def text_reads_as_numbers(values, sample=1000):
    """Whether the page takes a column of texts (None missing) for a numerical one: 80 % or more of the first ``sample`` present values of every
    ``n // (4 * sample)``-th are numbers (:func:`number_of`; array-stats.js ``inferValueType``)."""
    present = [v for v in values[::max(1, len(values) // (4 * sample))] if v is not None][:sample]
    return bool(present) and sum(1 for v in present if not math.isnan(number_of(v))) / len(present) >= 0.8


def parse_num_fmt(text):
    """The vendored file's ``parseNumFmt``: everything but digits, points and a leading minus removed, then read as a number."""
    return js_to_number(_NOT_NUMBER_PART.sub("", text))


def _js_string(v):
    """``String(v)``."""
    if isinstance(v, str):
        return v
    if v is None:
        return "null"
    if isinstance(v, (bool, np.bool_)):
        return "true" if v else "false"
    if isinstance(v, (int, float, np.integer, np.floating)):
        return js_number_string(v)
    return str(v)


def _num(v):
    return js_to_number(_js_string(v))


def is_boolean_column(values):
    """The page's ``isBooleanColumn``: booleans and nulls, at least one boolean."""
    seen = False
    for v in values:
        if v is None:
            continue
        if not isinstance(v, (bool, np.bool_)):
            return False
        seen = True
    return seen


def filter_text(value, boolean_column=False):
    """What DataTables hands a condition for a cell: ``''`` for null, ``Yes``/``No`` in a boolean column, a number as JavaScript writes it."""
    if boolean_column:
        return "" if value is None else ("Yes" if value else "No")
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    return _js_string(value)


# ---------------------------------------------------------------------------------------------------------------------------
# The conditions of SearchBuilder 1.4.2, each as ``(cell text, values) -> bool``
# ---------------------------------------------------------------------------------------------------------------------------

def _between(t, v):
    return (_num(v[0]) <= _num(t) <= _num(v[1])) if _num(v[0]) < _num(v[1]) else (_num(v[1]) <= _num(t) <= _num(v[0]))


def _between_fmt(t, v):
    a, b, x = parse_num_fmt(v[0]), parse_num_fmt(v[1]), parse_num_fmt(t)
    return (a <= x <= b) if a < b else (b <= x <= a)


#: The conditions of a date column that take a typed date (``plainDateConditions`` in ``utils/search-builder.js``).
_DATE_INPUT = ("=", "!=", "<", ">", "between", "!between")

#: ``SHOWN_DATE`` and ``TYPED_DATE`` of ``utils/search-builder.js`` (ASCII digits, as JavaScript's ``\d``).
_SHOWN_DATE = re.compile(r"([0-9]{4})[./-]([0-9]{1,2})[./-]([0-9]{1,2})(?:[T ][0-9]{1,2}[:.][0-9]{2}(?:[.:][0-9]{2})?)?")
_TYPED_DATE = re.compile(r"([0-9]{4})-([0-9]{2})-([0-9]{2})")
_MONTH_DAYS = (31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)


def _day_of(y, m, d):
    """``dayOf``: the day as ``YYYY-MM-DD`` when it is a real one, else None. ``Date.UTC`` reads a year below 100 as 1900 + year, so
    such a year is never the one asked for."""
    leap = y % 4 == 0 and (y % 100 != 0 or y % 400 == 0)
    if y < 100 or not 1 <= m <= 12 or not 1 <= d <= (29 if m == 2 and leap else _MONTH_DAYS[m - 1]):
        return None
    return f"{y:04d}-{m:02d}-{d:02d}"


def day_key(text):
    """``dayKey``: the day a cell shows, or None (empty, not a date, no such day)."""
    m = _SHOWN_DATE.fullmatch(text.strip(_JS_SPACE)) if isinstance(text, str) else None
    return _day_of(int(m[1]), int(m[2]), int(m[3])) if m else None


def typed_day(text):
    """``typedDay``: the day typed in a date condition (``YYYY-MM-DD``, a real day), or None."""
    m = _TYPED_DATE.fullmatch(text.strip(_JS_SPACE)) if isinstance(text, str) else None
    return _day_of(int(m[1]), int(m[2]), int(m[3])) if m else None


def _days(test, two):
    """A date condition of ``plainDateConditions``: the cell's day against the typed days, False when any of them is not a day."""
    def search(t, v):
        k, typed = day_key(t), [typed_day(x) for x in (v or [])]
        return k is not None and len(typed) == (2 if two else 1) and None not in typed and test(k, typed)
    return search


def _within(k, v):
    a, b = v
    return a <= k <= b if a < b else b <= k <= a


def _first(v):
    """``v[0]`` of the saved values: undefined (None) when none is saved."""
    return v[0] if v else None


def _empty(t):
    return t is None or len(t) == 0


CONDITIONS = {
    "string": {
        "=": lambda t, v: t == _first(v),
        "!=": lambda t, v: t != _first(v),
        "starts": lambda t, v: t.lower().startswith(v[0].lower()),
        "!starts": lambda t, v: not t.lower().startswith(v[0].lower()),
        "contains": lambda t, v: v[0].lower() in t.lower(),
        "!contains": lambda t, v: v[0].lower() not in t.lower(),
        "ends": lambda t, v: t.lower().endswith(v[0].lower()),
        "!ends": lambda t, v: not t.lower().endswith(v[0].lower()),
        "null": lambda t, v: _empty(t),
        "!null": lambda t, v: not _empty(t),
    },
    "num": {
        "=": lambda t, v: _num(t) == _num(v[0]),
        "!=": lambda t, v: _num(t) != _num(v[0]),
        "<": lambda t, v: _num(t) < _num(v[0]),
        "<=": lambda t, v: _num(t) <= _num(v[0]),
        ">=": lambda t, v: _num(t) >= _num(v[0]),
        ">": lambda t, v: _num(t) > _num(v[0]),
        "between": lambda t, v: _between(t, v),
        "!between": lambda t, v: not _between(t, v),
        "null": lambda t, v: _empty(t),
        "!null": lambda t, v: not _empty(t),
    },
    "numfmt": {
        "=": lambda t, v: parse_num_fmt(t) == parse_num_fmt(v[0]),
        "!=": lambda t, v: parse_num_fmt(t) != parse_num_fmt(v[0]),
        "<": lambda t, v: parse_num_fmt(t) < parse_num_fmt(v[0]),
        "<=": lambda t, v: parse_num_fmt(t) <= parse_num_fmt(v[0]),
        ">=": lambda t, v: parse_num_fmt(t) >= parse_num_fmt(v[0]),
        ">": lambda t, v: parse_num_fmt(t) > parse_num_fmt(v[0]),
        "between": lambda t, v: _between_fmt(t, v),
        "!between": lambda t, v: not _between_fmt(t, v),
        "null": lambda t, v: _empty(t),
        "!null": lambda t, v: not _empty(t),
    },
    "date": {
        "=": _days(lambda k, v: k == v[0], False),
        "!=": _days(lambda k, v: k != v[0], False),
        "<": _days(lambda k, v: k < v[0], False),
        ">": _days(lambda k, v: k > v[0], False),
        "between": _days(_within, True),
        "!between": _days(lambda k, v: not _within(k, v), True),
        "null": lambda t, v: _empty(t),
        "!null": lambda t, v: not _empty(t),
    },
}


def condition_family(column_type):
    """The conditions a column of this type gets: ``string``, ``num``, ``numfmt`` or ``date`` (the page's ``conditions`` option, else the
    file's default: the string ones)."""
    if "moment" in column_type or "luxon" in column_type:
        raise ValueError(f"The page loads no moment or luxon: {column_type!r}.")
    if column_type in ("num", "html-num", "az-num"):
        return "num"
    if column_type in ("num-fmt", "html-num-fmt"):
        return "numfmt"
    if column_type == "date":
        return "date"
    return "string"


# ---------------------------------------------------------------------------------------------------------------------------
# The rows a table passes
# ---------------------------------------------------------------------------------------------------------------------------

_TRUTHY, _FALSY = {"true", "1", "yes"}, {"false", "0", "no"}


def _translate(node, boolean_keys):
    """``searchBuilderPreDefined``'s translation: a condition saved on a boolean column as a number ('true') reads 'Yes' or 'No' as a string."""
    if not isinstance(node, dict):
        return node
    if isinstance(node.get("criteria"), list):
        return {**node, "criteria": [_translate(c, boolean_keys) for c in node["criteria"]]}
    if node.get("origData") not in boolean_keys:
        return node
    value = []
    for v in node.get("value") or []:
        s = _js_string(v).strip(_JS_SPACE).lower()
        value.append("Yes" if s in _TRUTHY else "No" if s in _FALSY else v)
    return {**node, "type": "string", "value": value}


def _empty_entry(node, column_type):
    """``emptyEntryCondition``: Empty or Not Empty for Equals or Not with the empty entry of a value list alone, else None (a typed box or a date)."""
    if node.get("value") != [""] or re.match("az-|date", _js_string(column_type) if column_type else ""):
        return None
    return {"=": "null", "!=": "!null"}.get(_js_string(node.get("condition")))


def _empty_by_name(node):
    """``searchBuilderPreDefined``'s second step: the empty entry by its name, by the type the criterion was SAVED with."""
    if not isinstance(node, dict):
        return node
    if isinstance(node.get("criteria"), list):
        return {**node, "criteria": [_empty_by_name(c) for c in node["criteria"]]}
    condition = _empty_entry(node, node.get("type"))
    return {**node, "condition": condition, "value": []} if condition else node


#: The column types whose "Equals" and "Not" are a typed box (``utils/search-builder.js`` ``TEXT_ONLY_TYPE``, ``TEXT_ONLY_NUM_TYPE``).
_TYPED = ("az-text", "az-num")
#: The conditions that compare a number, and a cell that holds one (``NUMBER_COMPARISONS``, ``holdsNoNumber``).
_COMPARISONS = ("=", "!=", "<", "<=", ">=", ">", "between", "!between")
_HOLDS_NUMBER = re.compile("[0-9]|Infinity")


def _has_empty_cell(values):
    """Whether some cell reads as ``''`` to a value list: null, or the empty text (``fastSelectInit`` makes an option with the key ``''``)."""
    return any(v is None or (isinstance(v, str) and v == "") for v in values)


class _Criterion:
    """One restored criterion: the column, the condition, its values, and whether it is filled."""

    def __init__(self, node, columns):
        self.column, self.filled, self.test, self.values, self.strip, self.fails, self.number = None, False, None, node.get("value"), False, False, False
        if "data" not in node:
            return                                    # ``rebuild`` looks for a column only where ``data`` is there, whatever ``origData`` says
        # the column with the criterion's key; with none, by the title in two lookups (the page's own run shows them apart): the TYPE (the condition
        # family, the tag strip, the list of Equals) is the FIRST column of that title and the DATA (the cells tested) the LAST
        keyed = [at for at, column in enumerate(columns) if column["key"] == node.get("origData")]
        found = keyed[:1] or [at for at, column in enumerate(columns) if column["title"] == node["data"]]
        if not found:
            return
        first, self.column = found[0], found[-1]
        column_type = columns[first]["type"]
        family = condition_family(column_type)
        table = CONDITIONS[family]
        condition = node.get("condition")
        if not isinstance(condition, str) or condition not in table:
            return
        # a saved value that is there and is not a list throws in the build (the page then clears the whole filter)
        self.fails = "value" in node and not isinstance(node["value"], list)
        # the tags go where SearchBuilder strips them (the type column is of markup) and where DataTables prepares the cell (the data column is)
        compares = "num" in column_type and condition in _COMPARISONS
        entry = _empty_entry(node, column_type) if compares else None
        self.test, self.number = table[entry or condition], compares and entry is None
        self.strip = "html" in column_type or "html" in columns[self.column]["type"]
        needed = 2 if condition in ("between", "!between") else 0 if condition in ("null", "!null") else 1
        given = self.values if isinstance(self.values, list) else []
        if family == "date" and condition in _DATE_INPUT:
            # plainDateConditions' isInputValid: every box holds a typed day (a box is empty where no value is saved)
            self.filled = all(k < len(given) and given[k] is not None and typed_day(_js_string(given[k])) is not None for k in range(needed))
        elif column_type not in _TYPED and condition in ("=", "!=") and family in ("string", "num", "numfmt"):
            # "Equals" and "Not" are a list of the column's values (fastSelectInit): the saved value is chosen in it when it is not
            # empty (it is added to the list if no row has it) or is empty and some cell is (the option ''); the vendored
            # isInputValidSelect calls the criterion unfilled only when the list shows its title. Not of a string column
            # (isInputValidInput, which reads inputs only) is filled whatever the list shows.
            wanted = given[0] if given else None
            chosen = wanted is not None and (_js_string(wanted) != "" or _has_empty_cell(columns[first]["values"]))
            self.filled = True if (family == "string" and condition == "!=") else chosen
        else:
            self.filled = all(k < len(given) and given[k] is not None and _js_string(given[k]) != "" for k in range(needed))
        if self.values is None:
            self.values = []

    def passes(self, texts, row):
        text = _NEWLINES.sub(" ", texts[self.column][row])
        if self.strip:
            text = _TAGS.sub("", text)
        if self.number and not _HOLDS_NUMBER.search(text):
            return False
        return bool(self.test(text, self.values))


class _Group:
    """One restored group: its logic and its children (criteria and groups)."""

    def __init__(self, node, columns):
        criteria = node.get("criteria")
        self.logic, self.children = None, []
        if criteria is None or (isinstance(criteria, list) and not criteria):
            return                                    # nothing is built for no criteria: the group has no logic and passes
        self.logic = node.get("logic", "AND")         # ``_applyPreDefDefaults``: a group with criteria and no logic is AND
        if isinstance(criteria, list):
            self.children = [_Group(n, columns) if "logic" in n or "criteria" in n else _Criterion(n, columns) for n in criteria]

    @property
    def filled(self):
        return any(c.filled for c in self.children)

    @property
    def fails(self):
        """Whether building the group throws: a criterion in it, at any depth, with a saved value that is not a list."""
        return any(c.fails for c in self.children)

    def passes(self, texts, row):
        logic = self.logic
        if logic == "AND":
            for node in self.children:
                if isinstance(node, _Criterion) and not node.filled:
                    continue
                if not node.passes(texts, row):
                    return False
            return True
        if logic == "OR":
            if not self.children:
                return True
            seen = False
            for node in self.children:
                if node.filled:
                    seen = True
                    if node.passes(texts, row):
                        return True
            return not seen
        return True


@rule("table.filter", 3)
def table_rows(n_rows, columns, config):
    """The indices of the rows that meet the filter builder's conditions, ascending, as int64.

    ``columns``: a list of ``{"key", "title", "type", "values"}``, one per column the table holds, in order: ``key`` the column's
    data key (a criterion's ``origData``), ``title`` its name, ``type`` the type DataTables gives it (``string``, ``num``,
    ``num-fmt``, ``date``, ``html``, ...: an input here, the page decides it), ``values`` its ``n_rows`` cells (None, bool, number or
    text; a list-valued Equals reads them for an empty one). ``config``: the saved builder, ``{"logic": "AND" | "OR", "criteria": [...]}``, a criterion ``{"condition", "data",
    "origData", "value": [text, ...]}`` (its ``type`` is read for the empty entry alone) and a nested group ``{"logic", "criteria"}``. Nothing is changed.
    """
    boolean_keys = {c["key"] for c in columns if is_boolean_column(c["values"])}
    columns = [{**c, "type": "string" if c["key"] in boolean_keys else c["type"]} for c in columns]
    criteria = config.get("criteria") if isinstance(config, dict) and isinstance(config.get("criteria"), list) else []
    if boolean_keys:
        criteria = [_translate(c, boolean_keys) for c in criteria]
    criteria = [_empty_by_name(c) for c in criteria]
    top = _Group({"logic": "OR" if isinstance(config, dict) and config.get("logic") == "OR" else "AND", "criteria": criteria}, columns)
    if top.fails:
        # initializeDataTable catches the throw and builds the table again with the filter cleared: every row stays
        return np.arange(n_rows, dtype=np.int64)
    texts = [[filter_text(v, c["key"] in boolean_keys) for v in c["values"]] for c in columns]
    return np.array([r for r in range(n_rows) if top.passes(texts, r)], dtype=np.int64)


# ---------------------------------------------------------------------------------------------------------------------------
# A box
# ---------------------------------------------------------------------------------------------------------------------------

def _lerp(a, b, t):
    """numpy's linear interpolation, in its two forms (``t >= 0.5`` counts from b)."""
    return b - (b - a) * (1 - t) if t >= 0.5 else a + (b - a) * t


def _quantile(sorted_values, p):
    """``numpy.quantile(values, p)``, method ``linear``, of values already sorted ascending."""
    n = len(sorted_values)
    position = (len(sorted_values) - 1) * p
    below = int(math.floor(position))
    above = min(below + 1, n - 1)
    return float(_lerp(sorted_values[below], sorted_values[above], position - below))


@rule("cellgene.boxes", 1)
def box_summary(values, whisker=1.5, bins=256, extremes=20):
    """The record of a box over ``values`` (a list or array; None, NaN and infinite entries are left out and counted).

    ``whisker``: the multiple of the IQR (1.5) or ``"range"`` (the page's: the minimum and maximum, no outliers). A dict with
    ``n``, ``n_no_value``, ``n_zero``, ``min``, ``lower``, ``q1``, ``median``, ``q3``, ``upper``, ``max``, ``mean``, ``sd`` (divides by
    n, 0 for one value), ``n_below``, ``n_above`` (the values beyond the whiskers), ``hist`` (int64 counts of ``bins`` equal bins),
    ``low`` (the ``extremes`` lowest values ascending) and ``high`` (the highest descending) padded with NaN, ``outliers`` (the kept
    extremes beyond the whiskers, lowest first) and ``not_drawn`` (the values beyond the whiskers not among them). A box with no value
    has ``n`` 0, NaN numbers, no histogram and the other counts 0.
    """
    all_values = np.array([math.nan if v is None else v for v in values], dtype=np.float64)
    x = np.sort(all_values[np.isfinite(all_values)])
    n = int(x.size)
    n_no_value = int(all_values.size - n)
    if n == 0:
        nan = math.nan
        return {"n": 0, "n_no_value": n_no_value, "n_zero": 0, "min": nan, "lower": nan, "q1": nan, "median": nan, "q3": nan,
                "upper": nan, "max": nan, "mean": nan, "sd": nan, "n_below": 0, "n_above": 0, "hist": np.zeros(bins, dtype=np.int64),
                "low": np.full(extremes, nan), "high": np.full(extremes, nan), "outliers": [], "not_drawn": 0}
    sorted_values = x.tolist()
    q1, median, q3 = (_quantile(sorted_values, p) for p in (0.25, 0.5, 0.75))
    lo, hi = sorted_values[0], sorted_values[-1]
    lower, upper = lo, hi
    if whisker != "range":
        iqr = q3 - q1
        low_fence = q1 - whisker * iqr
        high_fence = q3 + whisker * iqr
        a = int(np.searchsorted(x, low_fence, side="left"))             # the lowest value at or above the fence
        b = int(np.searchsorted(x, high_fence, side="right")) - 1       # the highest value at or below it
        lower = sorted_values[a] if a < n and sorted_values[a] <= q1 else q1
        upper = sorted_values[b] if b >= 0 and sorted_values[b] >= q3 else q3
    mean = float(x.sum()) / n
    with np.errstate(over="ignore"):                # a spread past the double range is infinity, as the page's and the core's
        squares = float(((x - mean) ** 2).sum())
    sd = math.sqrt(squares / n)
    first, last = (lo - 0.5, hi + 0.5) if lo == hi else (lo, hi)
    hist = np.histogram(x, bins=bins, range=(first, last))[0].astype(np.int64)
    low = np.full(extremes, math.nan)
    high = np.full(extremes, math.nan)
    k = min(extremes, n)
    low[:k] = x[:k]
    high[:k] = x[::-1][:k]
    outliers = [float(v) for v in low if v < lower] + [float(v) for v in high if v > upper]
    n_below, n_above = int(np.count_nonzero(x < lower)), int(np.count_nonzero(x > upper))
    return {"n": n, "n_no_value": n_no_value, "n_zero": int(np.count_nonzero(x == 0)), "min": lo, "lower": lower, "q1": q1,
            "median": median, "q3": q3, "upper": upper, "max": hi, "mean": mean, "sd": sd, "n_below": n_below, "n_above": n_above,
            "hist": hist, "low": low, "high": high, "outliers": outliers, "not_drawn": n_below + n_above - len(outliers)}


# ---------------------------------------------------------------------------------------------------------------------------
# A swarm's sample
# ---------------------------------------------------------------------------------------------------------------------------

@rule("swarm.sample", 1)
def swarm_sample(n, key, seed, limit, rows=None):
    """``(positions, rows)`` of the sampled cells of a group of ``n`` cells named ``key``. A copy of ``core/group_boxes_points.py`` 79-83:
    its test (``test_swarm_sample_equals_the_core``) detects drift from the core, it is not independent evidence.

    ``positions``: ``min(limit, n)`` distinct positions among the group's cells, drawn without replacement, in the order drawn (not
    sorted); a group of at most ``limit`` cells is sent whole, in a seeded random order. ``rows``: the dataset row of each (the
    group's cells' rows ``rows[position]``; None: the position is the row). ``seed`` is the request's whole number from 0.
    """
    m = min(limit, int(n))
    rng = np.random.default_rng([seed, zlib.crc32(key.encode("utf-8"))])
    pos = rng.choice(int(n), size=m, replace=False) if m < n else rng.permutation(int(n))
    pos = pos.astype(np.int64)
    return pos, (pos if rows is None else np.asarray(rows, dtype=np.int64)[pos])
