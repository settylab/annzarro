"""Adapters of the rows family: the rules ``table.filter@2`` and ``cellgene.boxes@1``.

``table.filter@2``. A node's value is an int64 ndarray of DATASET row positions (the rows format of the specification). The reference
``table_rows(n_rows, columns, config)`` returns positions WITHIN THE TABLE it is given (0..n_rows-1, ascending); this adapter returns those
positions mapped through the rows the node was given: ``rows[table_rows(...)]``. The node's value is therefore the reference's result
exactly when the node has no incoming rows and the table is the whole dataset (the rows are 0..n-1), and otherwise the incoming rows
picked at the reference's positions. Two kinds of node use the rule:

* a Cell Table's ``filter`` node. Its inputs are ``column:*`` nodes, one for each column a condition names; each holds the column over the
  rows the table shows (a raw array of numbers or text, or a factor ``{"codes", "levels"}``, whose codes are read back to their levels).
  The step's ``conditions`` is the saved SearchBuilder configuration. A column's TITLE is the ``data`` of a criterion that names it, its KEY
  the ``origData`` (the specification writes the key as ``<type>_<label>_<column or main>``, ``label`` being the part of the input's aspect
  after ``:``). A criterion naming a column that is not among the inputs would be skipped silently by the reference, so then the node's
  value is None. The table's columns are over the rows the table shows; the filter node has no rows input of its own, so its positions
  are dataset positions only when the table shows the whole dataset: when the specification's view holds a subset and the dataset size
  is not known to equal the columns' length, the value is None (a defect to mend where the graph is built: give the filter node the rows
  node as an input, and the positions are mapped);
* a plot's or a grouping's ``rows`` node (``conditions`` null, nothing to filter). Its value is the rows it was given (an int64 copy);
  with none given and the dataset size known (``spec["dataset"]["n_obs"]``, no subset active) it is 0..n-1, else None.

The rule's second version is the reference's: a date condition compares DAYS (a cell's leading ``YYYY-MM-DD``, the time part dropped), and
a criterion whose saved value is there and is not a list, on a column the table has and of a condition its type has, makes the page clear the
whole filter, so every row passes: the reference says so and this adapter maps that through. Where the adapter cannot tell which of the two
the page does, the value is None (never a number the page would not show). Every stop: a criterion naming a column that is not among the inputs
(it may be a column the table lacks, which is skipped, or one it has, whose bad value would pass every row); a column of odd text shapes
(formatted numbers, tags with digits, hex, binary or octal cells, non-ASCII whitespace or digits next to ASCII digits); an impossible or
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


def _criteria(group):
    """Every criterion dict of a saved configuration, nested groups included."""
    found = []
    if isinstance(group, dict):
        for item in group.get("criteria") or []:
            if isinstance(item, dict):
                found.append(item)
                found.extend(_criteria(item))
    return found


def _key_for(label, origins):
    """The origData a column labelled ``label`` goes by: the label itself, else ``<type>_<label>_<column>``; the label when none names it."""
    if label in origins:
        return label
    plain = re.sub(r"\s+", "_", label)
    pattern = re.compile(r"[^_]+_" + re.escape(plain) + r"_[^_]*(__.*)?")
    return next((o for o in origins if pattern.fullmatch(o)), label)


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
#: A cell both ``parseFloat`` and ``isFinite`` read as a number (a decimal one, spaces around allowed), and a letter that can still make a cell with
#: digits a number or a formatted one (``0x10``, ``0b1``, ``1k``: ``r``, ``f`` and ``k`` are stripped by the formatted-number detectors).
_NUMBER = re.compile(r"[ \t\n\r]*[+-]?(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE][+-]?[0-9]+)?[ \t\n\r]*", re.ASCII)
_NUMBER_LETTERS = "exborfk"
#: A cell JS ``Number`` reads in base 16, 2 or 8 (``0xa``, ``0B1``, ``0o7``), with any letters or digits after the prefix (the letters of a hex number
#: include ``a``, ``c`` and ``d``, so the letter test cannot tell it from a label) and, around it, spaces or any formatted-number character: DataTables
#: types such a column ``num`` or ``num-fmt``, so it is a stop whatever it holds.
_RADIX = re.compile(r"[^0-9A-Za-z]*0[xXbBoO][0-9A-Za-z]*[^0-9A-Za-z]*", re.ASCII)


def _parses(text):
    m = _ISO_DATE.fullmatch(text)
    if not m:
        return False
    y, mo, d = int(m[1]), int(m[2]), int(m[3])
    leap = y % 4 == 0 and (y % 100 != 0 or y % 400 == 0)
    return 1 <= mo <= 12 and 1 <= d <= (29 if mo == 2 and leap else (31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)[mo - 1]) \
        and int(m[4] or 0) < 24 and int(m[5] or 0) < 60 and int(m[6] or 0) < 60


def _kind(text):
    """How DataTables' detectors take one cell of text: ``dash`` (``-`` counts as empty), ``date`` (fits ``_re_date``), ``num``, ``text`` (no detector
    but the tag one can take it), or ``odd`` (digits that a number or a formatted-number or tag detector may take: not known here)."""
    if text == "-":
        return "dash"
    if _DT_DATE.fullmatch(text):
        return "date"
    if _NUMBER.fullmatch(text) and math.isfinite(float(text)):
        return "num"
    digits = re.search("[0-9]", text) is not None
    if not digits:
        return "text"
    if "<" in text or _RADIX.fullmatch(text):
        return "odd"
    return "text" if any(c.isascii() and c.isalpha() and c.lower() not in _NUMBER_LETTERS for c in text) else "odd"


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


def _table_columns(inputs, aspects, config):
    """The ``columns`` argument of ``table_rows`` from the column inputs, or None when an input or a named column is missing."""
    criteria = _criteria(config)
    origins = [c["origData"] for c in criteria if isinstance(c.get("origData"), str)]
    columns = []
    for value, aspect in zip(inputs, aspects):
        if _base(aspect) != "column":
            continue
        if value is None:
            return None
        label = _label(aspect)
        key = _key_for(label, origins)
        title = next((c.get("data") for c in criteria if c.get("origData") == key and isinstance(c.get("data"), str)), label)
        cells, kind = _column_values(value)
        if key in origins:                              # only a column a condition names needs the page's type
            kind = _typed(key, cells, kind)
            if kind is None:
                return None
        columns.append({"key": key, "title": title, "type": kind, "values": cells})
    named = {c["key"] for c in columns}
    if any(o not in named for o in origins):
        return None
    return columns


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
    config = step.get("conditions")
    columns = _table_columns(inputs, aspects, config)
    if columns is None:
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
