"""Evaluators of the family cellplot: what a Cell Plot's colour, mask, colour range and draw order are, and which rows a table passes.

All of it is JavaScript math, so each function calls the reference of its rule (``reference/page.py``, ``reference/rows.py``); this module only
reads the inputs the page would hold and hands them over:

* ``table.filter``: the columns the builder's record names for each condition (``#column:*`` nodes, read through ``ctx.read_source`` over the shown
  cells; a grouping's column by the names of its groups and a score's by its values, both made here) and the saved builder go to ``table_rows``; a
  condition the record leaves undecided is refused (``table_criterion``); ``rows`` are POSITIONS among the shown cells (0..n-1, ascending), the table's own row numbers. A plot's ``#rows``
  node passes on the rows of the table it follows. A live search text is DataTables' own and not computed: refused (``search_text``).
* ``color.log10`` on the colour of ``#color`` (float32 as the page holds it, a stored source, or the raw output of a grouping or score node).
* ``points.drop`` on the plot's points: with a table filter and ``removeNonTableEntries`` only the table's points are the plot's (the others are
  counted by the page as table_filtered, which is no output); without ``remove`` they are drawn grey, with no colour rule applied to them.
  The colour mask (hide NaN, hide outliers) applies to the table's points only; an outlier is outside the range drawn, that of all points drawn
  (``createFilterMask``).
* ``color.domain`` over the colours of every shown cell with ``keep`` the points drawn apart from the outlier rule (so the mask comes first).
* ``draw.order`` over the colours of the points drawn (the trace the page sorts), as positions among those points.

* a grouping that is the colour: the groups its ``visible`` field turns off are not drawn (``group-shown-codes.js hiddenCells``, counted by the
  page apart from every other reason, so they only lower ``drawn`` and leave the range out); an inner grouping with off levels is refused.
* the entries of the legend hidden by a click (``color.hiddenLevels``): the points of those levels are not drawn, and no other count changes.
  Grey points have a trace of their own and stay. A numerical colour has no entries.
* a plot above the site's ``large_plot_points`` is drawn by the page's large-plot mode (a colour range over every cell, binned draw order, no
  table filter): not modelled, refused (``large_plot_mode``).

A colour that follows the focus without a stored gene, or any ``z`` that the page may fill from a third axis of the embedding, is the page's
decision at open: ``Refused("decided_at_open")``.
"""
import decimal
import itertools
import json
import math

import numpy as np

from annzarro.agent.plotspec import requests
from annzarro.agent.check import panel_type_of
from annzarro.agent.plotspec.elements import COLUMNS_KEY, column_key
from annzarro.agent.plotspec.evaluators import _table_columns, groups, scores
from annzarro.agent.plotspec.reference import groups as ref_groups, page, rows as ref_rows
from annzarro.agent.schema import panel_schema

_MEMO = "cellplot"
GROUP_COLOURS = 64                         # utils/categories.js: a colour with more categories is drawn in groups (the page may hold ranks)
LARGE_PLOT_POINTS = 1_000_000              # the built-in ui.defaults.large_plot_points; a site's own is ``ctx.site["large_plot_points"]``


def _refused_class():
    """``evaluate.Refused``, imported when needed: ``evaluate`` imports this package, so a module-level import would be circular."""
    from annzarro.agent.plotspec.evaluate import Refused as refused
    return refused


def Refused(*args, **kw):                                              # noqa: N802  (reads as the class at each ``raise``)
    return _refused_class()(*args, **kw)


# ------------------------------------------------------------------------------------------------ the spec's nodes

def _nodes(ctx):
    return ctx.spec.get("nodes") or {}


def _aspect(ctx, panel, aspect):
    """``(node id, node)`` of the element of ``panel`` with this aspect, or ``(None, None)``."""
    for node_id, node in _nodes(ctx).items():
        if node.get("panel") == panel and node.get("aspect") == aspect:
            return node_id, node
    return None, None


def _step(node, rule):
    return next((s for s in (node or {}).get("steps") or [] if s["rule"].partition("@")[0] == rule), None)


def _n_shown(ctx):
    if ctx.rows is not None:
        return int(len(ctx.rows))
    from annzarro.core import cell_sources
    with cell_sources.root(ctx.reader, ctx.path) as store:
        return cell_sources.n_cells(store)


def _read(ctx, node):
    """The column a node's source names, over the shown cells, as the page holds it: a number that is not finite is missing (wire.js ``toPlainArray``)."""
    source = node.get("source") or {}
    if source.get("axis") == "genes":
        raise Refused("gene_axis", "A source over genes is not read by the evaluator.")
    column = ctx.read_source(source)
    if column.values.dtype.kind == "f":
        return column._replace(values=np.where(np.isfinite(column.values), column.values, np.nan))
    return column


# ------------------------------------------------------------------------------------------------ table.filter

def _cells_of(column):
    """The cells of a column as the page holds them: None for a missing value, a string, number or bool."""
    values = column.values
    if column.kind == "category":
        categories = list(column.categories)
        return [None if int(c) < 0 or int(c) >= len(categories) else categories[int(c)] for c in values], "string"
    if column.kind == "number":
        cells = values.tolist()
        return [None if isinstance(v, float) and math.isnan(v) else v for v in cells], "num"
    if column.kind == "bool":
        return [None if v is None else bool(v) for v in values.tolist()], "string"
    return [None if v is None else str(v) for v in values.tolist()], "string"


def _provided(ctx, node):
    """``(cells, kind)`` of a table column another panel makes: the names of a grouping's groups, or a score, as the page's cells read."""
    config, label = ctx.config(node["panel"]), node["aspect"].partition(":")[2]
    refs = {column_key(c): c for c in config.get(COLUMNS_KEY) or [] if isinstance(c, dict) and label in (str(c.get("key")), column_key(c))}
    if len(refs) != 1:
        raise Refused("table_column", "The table column is not told apart from another here.")
    ref = next(iter(refs.values()))
    if ref.get("type") == requests._GROUP:
        if ctx.config(ref["key"]).get("partitionings") is None:
            raise Refused("input_not_ok", "The grouping of a table column has no stored configuration.")
        return groups.named_cells(ctx.config(ref["key"]), _grouping(ctx, ref["key"])), "string"
    if ref.get("type") == groups._SCORE:
        values = scores.column_score(ctx, ref["key"], ref.get("column"), ref.get("layer"))
        return [_seven_digits(v) for v in np.asarray(values, dtype=np.float64).tolist()], _table_columns.column_type(ref["type"], [], "num")
    raise Refused("table_column", f"A table column of the type {ref.get('type')!r} is not read by the evaluator.")


_SEVEN = decimal.Context(prec=7, rounding=decimal.ROUND_HALF_UP)


def _seven_digits(v):
    """``Number(v.toPrecision(7))``, what a score's cell gives the filter (table-scores.js ``render``); None for a cell with no score."""
    return None if math.isnan(v) else float(_SEVEN.create_decimal_from_float(v)) if math.isfinite(v) else v


def _table_column(ctx, node_id):
    """``(cells, type)`` of a table's column: the type the page's DataTables gives it, from the one emulation (``_table_columns``)."""
    node = _nodes(ctx).get(node_id) or {}
    if not node.get("source"):
        return _provided(ctx, node)
    cells, kind = _cells_of(_read(ctx, node))
    kind = _table_columns.column_type(node["source"]["slot"], cells, kind)
    if kind is None:
        raise Refused("table_column_type", f"The type the page gives the table column {node_id!r} is not known (formatted numbers, hex, odd spaces, impossible days or cells of mixed kinds).",
                      hint="The page filters by this column all the same. Read the number of rows under the table on the page or in a drawing of it, if you can, or ask the user.")
    return cells, kind


def table_filter(ctx, node_id, node, step):
    """``rows`` (positions among the shown cells that pass) and their number ``passing``."""
    followed = [i for i in node.get("inputs") or [] if _step(_nodes(ctx).get(i), "table.filter")]
    if followed:                                                   # a plot's rows are the rows of the table it follows
        found = ctx.result(followed[0], "table.filter")
        if found is None:
            raise Refused("input_not_ok")
        rows = np.asarray(found["rows"], dtype=np.int64)
        return {"rows": rows, "passing": int(rows.size)}
    if step.get("search"):
        raise Refused("search_text", "The live search text of a table is DataTables' own and is not computed.")
    if panel_schema()["panelTypes"][panel_type_of(node["panel"])].get("entity") == "genes":
        raise Refused("gene_axis", "The rows of a gene table are not read by the evaluator.")
    try:
        columns, config = _table_columns.bound_columns(step, lambda name: _table_column(ctx, name))      # the columns the builder decided
    except _table_columns.CriterionStop as stop:
        raise Refused("table_criterion", str(stop)) from stop
    n = len(columns[0]["values"]) if columns else _n_shown(ctx)
    rows = ref_rows.table_rows(n, columns, config) if config else np.arange(n, dtype=np.int64)
    return {"rows": rows, "passing": int(rows.size)}


# ------------------------------------------------------------------------------------------------ the plot's data

def _plot(ctx, node):
    """What the plot of this node's panel holds (memoised): the points, the colour as drawn, the table, the bounds in drawn units."""
    panel = node["panel"]
    key = (_MEMO, panel)
    if key in ctx.columns:
        return ctx.columns[key]
    made = _make_plot(ctx, panel)
    if made.entry_off is not None:                                  # the hidden legend entries: of the table's points only, the grey ones have none
        made.counts["drawn"] -= int(np.count_nonzero(made.mask & made.entry_off))
        made.mask &= ~made.entry_off
    ctx.columns[key] = made
    return made


def _bound(value, log, units):
    """A typed colour bound in the units the plot draws."""
    return page._bound(value, log and units == "data")


class _Plot:
    pass


def _js_number(v):
    """``Number(v)`` of a JSON value: true 1, false 0, "" and blanks 0, hex with its prefix, a one-element array the number of the text of its element (a boolean inside is the word, so NaN)."""
    if isinstance(v, bool):
        return 1.0 if v else 0.0
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, str):
        return ref_rows.js_to_number(v)
    if v is None:
        return 0.0
    if isinstance(v, list):                                           # String([x]) is String(x): "" for none, NaN beyond one element
        if len(v) > 1:
            return math.nan
        if not v:
            return 0.0
        return math.nan if isinstance(v[0], bool) else _js_number(v[0])   # String([true]) is "true"
    return math.nan                                                   # an object is "[object Object]"


def _large_points(ctx):
    """The site's ``large_plot_points`` (``ctx.site``, the lines the server serves) as the page reads it (config.js: ``v !== null && v >= 0``, then
    ``Number(v)``; large-plot-controls.js ``largeThreshold``), else the built-in default. Chosen: follow ``Number()`` exactly rather than refuse."""
    value = (getattr(ctx, "site", None) or {}).get("large_plot_points")
    if value is None:
        return LARGE_PLOT_POINTS
    number = _js_number(value)
    if not number >= 0:                                              # a negative or NaN line is not taken
        return LARGE_PLOT_POINTS
    return int(number) if math.isfinite(number) and number == int(number) else number


def _inner_visible(ctx, config, depth=0):
    """Whether a grouping that ``config`` uses (nested) has a ``visible`` field: its off levels turn off groups of this one (``offBy``)."""
    for part in (config or {}).get("partitionings") or []:
        source = part.get("source") or {}
        if source.get("type") == requests._GROUP and depth < 8:
            inner = ctx.config(source.get("key"))
            if inner.get("visible") or _inner_visible(ctx, inner, depth + 1):
                return True
    return False


def _grouping(ctx, panel):
    """The product's grouping of the panel over the cells shown (memoised): its group keys are what ``visible`` names."""
    key = (_MEMO, "grouping", panel)
    if key not in ctx.columns:
        from annzarro.agent.plotspec.evaluators import groups
        ctx.columns[key] = groups._grouping_of(ctx, ctx.config(panel), ctx.rows)
    return ctx.columns[key]


def _group_hidden(ctx, node_id, codes):
    """The cells of the groups the grouping's ``visible`` turns off, as a mask over the shown cells (None when no group is off)."""
    panel = _nodes(ctx)[node_id]["panel"]
    config = ctx.config(panel)
    visible = config.get("visible")                                 # the normalised field: valid keys only, or absent
    if _inner_visible(ctx, config):
        raise Refused("groups_off_inner", "A level turned off in a grouping this one uses turns groups off here; not modelled.")
    if visible is None:
        return None
    keys = [g["key"] for g in _grouping(ctx, panel).groups]
    off = [i for i, key in enumerate(keys) if not ref_groups._is_shown(list(key), visible)]
    return np.isin(np.asarray(codes), off) if off else None


def _no_value_line(names):
    """The id of the cells with no value beside levels of these ``names``, and the id of the level named ``NA`` (None without a name that reads
    so): hidden-levels.js ``noValueLine``."""
    taken = {str(n) for n in names}
    if not any(n.strip() == "NA" for n in taken):
        return "NA", None
    ids = (itertools.chain(["NA (no value)"], (f"NA (no value {k})" for k in itertools.count(2))), ("c:" * k + "NA" for k in itertools.count(1)))
    return tuple(next(i for i in each if i not in taken) for each in ids)


def _entry_hidden(ctx, values, codes, group_panel, levels, hidden, names=None):
    """The cells whose legend entry the plot hides, as a mask (legend-entries.js ``legendKey``): an entry is known by its group's key as JSON,
    else by its name as Plotly text (escape-html.js); the cells with no value are the entry ``NA``, or ``Not in any group`` for a grouping.
    ``names``: the column's levels. Beside a level named ``NA`` the two have ids of their own, and a stored ``NA`` hides both (hidden-levels.js)."""
    if group_panel is not None:
        keys = [json.dumps(list(g["key"]), ensure_ascii=False, separators=(",", ":")) for g in _grouping(ctx, group_panel).groups]
        missing, entries, levels = "Not in any group", [keys[int(c)] if c >= 0 else None for c in codes.tolist()], len(keys)
    else:
        named = {v: ref_rows._js_string(v).replace("&", "&amp;").replace("<", "&lt;").replace("%{", "%\u200b{") for v in set(values.tolist())}
        missing, group = _no_value_line([ref_rows._js_string(v) for v in (names if names is not None else named) if v is not None])
        if group is not None:
            named = {v: group if name == "NA" else name for v, name in named.items()}
            hidden = set(hidden) | ({missing, group} if "NA" in hidden else set())
        entries, levels = [named[v] for v in values.tolist()], max(levels or 0, len(named) - (None in named))
    if levels > GROUP_COLOURS:
        raise Refused("hidden_levels_many", "Above 64 levels one legend entry stands for several levels: which are hidden is not computed.")
    return np.asarray([(missing if page._missing_category(v) else e) in hidden for v, e in zip(values.tolist(), entries)], dtype=bool)


def _text_numbers(ctx, node, column):
    """The numbers the page draws of an ``obs`` column of texts that are mostly numbers, or None when it is no such column. A stored text column has
    levels here too, but the server sends the page none, so the page looks at the texts (plot-make.js ``loadAxisData``)."""
    if column.kind not in ("category", "text") or ctx.reader.get_obs_var_codes("cells", ctx.path, column_name=node["source"]["key"], indices=[0]) is not None:
        return None
    texts = [None if v is None else ref_rows._js_string(v) for v in _cells_of(column)[0]]
    if not ref_rows.text_reads_as_numbers(texts):
        return None
    read = {t: math.nan if t is None else ref_rows.number_of(t) for t in set(texts)}
    return np.asarray([read[t] for t in texts], dtype=np.float64)


def _axis(ctx, node):
    """The values of an axis over the shown cells; a text column of numbers is placed as the numbers are."""
    column = _read(ctx, node)
    numbers = _text_numbers(ctx, node, column) if (node.get("source") or {}).get("slot") == "obs" else None
    return np.asarray(column.values) if numbers is None else numbers


def _colour(ctx, panel, n, entries_off=()):
    """``(values over the shown cells, kind 'numerical'|'categorical'|None, log floor or None, the colour node's step, the cells of the
    groups turned off or None, the number of levels of a stored category, the cells of the legend entries ``entries_off`` or None)``.
    A category is held as the page holds it: level text."""
    node_id, node = _aspect(ctx, panel, "color")
    if node is None:
        return None, None, None, None, None, None, None
    hidden, levels, codes, group_panel, categories = None, None, None, None, None
    source = node.get("source")
    step = _step(node, "color.log10")
    values, kind = None, None
    if source:
        if source.get("follows") == "focus" and not source.get("column"):
            raise Refused("decided_at_open", "The colour follows the focused gene or cell.")
        column = _read(ctx, node)
        if column.kind == "number":
            values, kind = np.asarray(column.values, dtype=np.float32).astype(np.float64), "numerical"
        elif column.kind == "category":
            categories = list(column.categories)
            values, kind, levels = np.asarray(_cells_of(column)[0], dtype=object), "categorical", len(categories)
        elif column.kind in ("bool", "text"):
            values, kind = np.asarray([None if v is None else ref_rows._js_string(v) for v in column.values.tolist()], dtype=object), "categorical"
        else:
            raise Refused("source_kind", f"A colour of kind {column.kind!r} is not read by the evaluator.")
        numbers = _text_numbers(ctx, node, column) if source.get("slot") == "obs" else None
        if numbers is not None:
            values, kind, levels = numbers, "numerical", None
    else:
        for i in node.get("inputs") or []:
            groups, score = ctx.result(i, "groups.build"), None
            for rule_id, found in (ctx.raw.get(i) or {}).items():
                if rule_id.startswith("score.") and "score" in found:
                    score = found
            if groups is not None:
                if "codes" not in groups:
                    raise Refused("input_not_ok", "The grouping gave no codes.")
                codes = np.asarray(groups["codes"])
                names = list(groups.get("groups") or [])
                if codes.size and int(codes.max()) >= len(names):
                    raise Refused("input_not_ok", "The grouping's codes name a group it does not list.")
                values = np.asarray([None if c < 0 else names[int(c)] for c in codes.tolist()], dtype=object)    # group names, as the page holds them
                kind, hidden, group_panel = "categorical", _group_hidden(ctx, i, codes), _nodes(ctx)[i]["panel"]
            elif score is not None:
                values, kind = np.asarray(score["score"], dtype=np.float32).astype(np.float64), "numerical"
            elif any(s["rule"].startswith(("groups.build", "score.")) for s in (_nodes(ctx).get(i) or {}).get("steps") or []):
                raise Refused("input_not_ok")
        if values is None:
            raise Refused("decided_at_open", "The colour is not a source this evaluator reads.")
        if len(values) != n:
            raise Refused("input_not_ok", "The colour node does not cover the shown cells.")
    floor = None
    if step is not None and step.get("on") and kind == "numerical":
        values, floor = page.log_color_values(values, step.get("floor"))
        floor = None if floor is None else float(floor)
    off = _entry_hidden(ctx, values, codes, group_panel, levels, set(entries_off), categories) if entries_off and kind == "categorical" else None
    return values, kind, floor, step, hidden, levels, off


def _make_plot(ctx, panel):
    m = _Plot()
    m.panel = panel
    m.n = _n_shown(ctx)
    if m.n > _large_points(ctx):
        raise Refused("large_plot_mode", f"Above {_large_points(ctx)} cells the page draws in large-plot mode (colour range over every cell, binned order).",
                      _large_points(ctx))
    ids = {a: _aspect(ctx, panel, a) for a in ("x", "y", "z", "rows", "mask", "colorScale", "draw")}
    for a in ("x", "y"):
        if ids[a][1] is None:
            raise Refused("decided_at_open", f"The {a} axis is chosen by the page at open.")
    m.axes = [_axis(ctx, ids[a][1]) for a in ("x", "y")]
    m.z = _axis(ctx, ids["z"][1]) if ids["z"][1] is not None else None
    for a in m.axes + ([m.z] if m.z is not None else []):
        if len(a) != m.n:
            raise Refused("input_not_ok", "An axis does not cover the shown cells.")
    m.colour, m.kind, m.floor, m.log_step, m.hidden, m.levels, m.entry_off = _colour(
        ctx, panel, m.n, ((ids["mask"][1] or {}).get("settings") or {}).get("hiddenLevels") or ())
    mask_step = _step(ids["mask"][1], "points.drop") or {}
    if m.kind == "categorical" and m.levels and m.levels > GROUP_COLOURS and mask_step.get("hide_nan"):
        raise Refused("decided_at_open", "A colour of more than 64 categories may be held by the page as ranks, which Hide NaN does not read.")
    scale_step = _step(ids["colorScale"][1], "color.domain") or {}
    m.scale_step = scale_step
    m.log = bool((m.log_step or {}).get("on"))
    m.units = scale_step.get("units")
    # the table: positions among the shown cells that pass, and whether the plot drops the others
    m.in_table, m.remove, m.has_table = np.ones(m.n, dtype=bool), False, False
    rows_node = ids["rows"][1]
    if rows_node is not None:
        followed = [i for i in rows_node.get("inputs") or [] if _step(_nodes(ctx).get(i), "table.filter")]
        if followed:
            found = ctx.result(ids["rows"][0], "table.filter")
            if found is None:
                raise Refused("input_not_ok")
            m.in_table = np.zeros(m.n, dtype=bool)
            m.in_table[np.asarray(found["rows"], dtype=np.int64)] = True
            m.remove = bool((_step(rows_node, "table.filter") or {}).get("remove"))
            m.has_table = True
    m.three_d = m.z is not None
    if m.z is None and any(k.get("key") == "z" for k in (ids["draw"][1] or {}).get("decided_at_open") or []):
        m.three_d = _third_axis(ctx, ids["x"][1])
    m.drawn_min, m.drawn_max = (_bound(scale_step.get(k), m.log, m.units) for k in ("min", "max"))
    _mask(ctx, m, mask_step)
    return m


def _third_axis(ctx, x_node):
    """Whether the embedding of the x axis has a third column (the page then makes the plot 3D when the document has no ``z``)."""
    source = (x_node or {}).get("source") or {}
    if source.get("slot") not in ("obsm",) or not str(source.get("column", "")).isdigit():
        return False
    try:
        ctx.read_source({**source, "column": "2"})
    except _refused_class():
        return False
    raise Refused("decided_at_open", "The page may add a third axis of the embedding.")


def _take(a, idx):
    return None if a is None else a[idx]


def _mask(ctx, m, step):
    """The drawn points: ``m.mask`` over the shown cells, ``m.keep`` (the points drawn apart from the outlier rule) and the exclusive counts."""
    hide_nan, hide_out = bool(step.get("hide_nan")), bool(step.get("hide_outliers"))
    table = m.in_table
    plotted = table | (not m.remove)                              # the points the plot holds: the table's, and the grey ones unless removed
    t_idx = np.flatnonzero(table)
    o_idx = np.flatnonzero(~table & plotted)
    kind = {"numerical": "numerical", "categorical": "categorical"}.get(m.kind)
    off = m.hidden if m.hidden is not None else np.zeros(m.n, dtype=bool)        # the groups turned off: left out whatever else holds
    grey = page.drawn_points(m.axes[0][o_idx], m.axes[1][o_idx], _take(m.z, o_idx)) if o_idx.size else None
    low = high = None

    def run(outliers):
        return page.drawn_points(
            m.axes[0][t_idx], m.axes[1][t_idx], _take(m.z, t_idx), None if m.colour is None else m.colour[t_idx],
            colour_kind=kind or "numerical", hide_nan=hide_nan, hide_outliers=outliers, color_min=low, color_max=high)

    # the colours the range reads (createFilterMask): of every point drawn apart from the outlier rule, the grey ones too; the rule then hides the
    # table's points outside that range
    m.keep = np.zeros(m.n, dtype=bool)
    full = run(False)
    m.keep[t_idx] = full["mask"] & ~off[t_idx]
    if grey is not None:
        m.keep[o_idx] = grey["mask"] & ~off[o_idx]
    m.range = None
    if m.kind == "numerical":
        m.range = low, high = page.color_domain(m.colour, m.drawn_min, m.drawn_max, bool(m.scale_step.get("center")), keep=m.keep)
        if hide_out:
            if m.has_table:                                         # nothing finite is drawn: of the table's points none is outside a bound that is not there
                low, high = -math.inf if math.isnan(low) else low, math.inf if math.isnan(high) else high
            full = run(True)
    m.mask = np.zeros(m.n, dtype=bool)
    m.mask[t_idx] = full["mask"] & ~off[t_idx]
    m.counts = {k: full[k] for k in ("drawn", "no_xyz", "no_color", "outliers", "color_nan", "color_outliers")}
    m.counts["drawn"] = int(np.count_nonzero(m.mask))
    if grey is not None:
        m.counts["drawn"] += int(np.count_nonzero(m.keep[o_idx]))
        m.counts["no_xyz"] += grey["no_xyz"]


# ------------------------------------------------------------------------------------------------ the rules

def color_log10(ctx, node_id, node, step):
    m = _plot(ctx, node)
    if m.kind != "numerical":
        raise Refused("not_numeric_colour", "The log scale applies to a numerical colour only.")
    if not step.get("on"):
        raise Refused("off", "The log scale is off.")
    if m.floor is None:
        return {"floor": math.nan}                                    # no positive value: every colour is missing
    return {"floor": m.floor}


def points_drop(ctx, node_id, node, step):
    m = _plot(ctx, node)
    return dict(m.counts)


def color_domain(ctx, node_id, node, step):
    m = _plot(ctx, node)
    if m.kind != "numerical":
        raise Refused("not_numeric_colour", "The colour range applies to a numerical colour only.")
    return dict(zip(("lo", "hi"), m.range))


def draw_order(ctx, node_id, node, step):
    m = _plot(ctx, node)
    if m.kind != "numerical":
        raise Refused("not_numeric_colour", "The draw order sorts by a numerical colour only.")
    drawn = np.flatnonzero(m.mask)
    scale = ctx.config(node["panel"]).get("colorScale")
    order = page.draw_order(
        m.colour[drawn], scale=scale, centred=bool(m.scale_step.get("center")), color_min=m.drawn_min, color_max=m.drawn_max,
        by_color=bool(step.get("by_color", True)), three_d=m.three_d)
    return {"order": order}


EVALUATORS = {"table.filter": table_filter, "color.log10": color_log10, "points.drop": points_drop, "color.domain": color_domain,
              "draw.order": draw_order}
