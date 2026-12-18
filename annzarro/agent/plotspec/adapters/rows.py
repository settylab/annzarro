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
the page does, the value is None (never a number the page would not show): a criterion naming a column that is not among the inputs (it
may be a column the table lacks, which is skipped, or one it has, whose bad value would pass every row), and a column of dates whose
type DataTables' own detection leaves uncertain (see ``_dates``).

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


#: DataTables' ``_re_date`` (the shapes it tries to read as a date), and the shapes whose ``Date.parse`` is known to read (a month 1-12, a day 1-31,
#: a time of 00:00 to 23:59:59), which is what decides the type ``date``; any other shape that fits the first is not known either way.
_DT_DATE = re.compile(r"[0-9]{2,4}[./-][0-9]{1,2}[./-][0-9]{1,2}(?:[T ][0-9]{1,2}[:.][0-9]{2}(?:[.:][0-9]{2})?)?", re.ASCII)
_ISO_DATE = re.compile(r"([0-9]{4})-([0-9]{2})-([0-9]{2})(?:[T ]([0-9]{2}):([0-9]{2})(?::([0-9]{2}))?)?", re.ASCII)


def _parses(text):
    m = _ISO_DATE.fullmatch(text)
    return bool(m) and 1 <= int(m[2]) <= 12 and 1 <= int(m[3]) <= 31 and int(m[4] or 0) < 24 and int(m[5] or 0) < 60 and int(m[6] or 0) < 60


def _dates(cells):
    """Whether DataTables types a column of text ``date``: True, False, or None when it is not known. The type is ``date`` when every cell is empty or
    fits ``_re_date`` and parses as a date, and at least one cell is not empty (an all-empty column is ``num``)."""
    shown = [c for c in cells if not (c is None or c == "")]
    if not shown or not all(isinstance(c, str) for c in shown) or not all(_DT_DATE.fullmatch(c) for c in shown):
        return False
    return True if all(_parses(c) for c in shown) else None


def _typed(key, cells, kind):
    """The type the page gives a column: ``az-text`` over VALUE_LIST_MAX distinct values, ``az-num`` for a numeric score column, the type read otherwise."""
    if key.split("_")[0] not in _DATASET_TYPES:
        return "az-num" if kind == "num" else None
    if len(set(cells)) > VALUE_LIST_MAX:
        return "az-num" if kind == "num" else "az-text"
    if kind == "string":
        dated = _dates(cells)
        return None if dated is None else "date" if dated else kind
    return kind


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
