"""Evaluators of the family cellplot: what a Cell Plot's colour, mask, colour range and draw order are, and which rows a table passes.

All of it is JavaScript math, so each function calls the reference of its rule (``reference/page.py``, ``reference/rows.py``); this module only
reads the inputs the page would hold and hands them over:

* ``table.filter``: the columns of the table (its ``#column:*`` nodes, read through ``ctx.read_source`` over the shown cells) and the saved
  builder go to ``table_rows``; ``rows`` are POSITIONS among the shown cells (0..n-1, ascending), the table's own row numbers. A plot's ``#rows``
  node passes on the rows of the table it follows. A live search text is DataTables' own and not computed: refused (``search_text``).
* ``color.log10`` on the colour of ``#color`` (float32 as the page holds it, a stored source, or the raw output of a grouping or score node).
* ``points.drop`` on the plot's points: with a table filter and ``removeNonTableEntries`` only the table's points are the plot's (the others are
  counted by the page as table_filtered, which is no output); without ``remove`` they are drawn grey, with no colour rule applied to them.
  The colour mask (hide NaN, hide outliers) applies to the table's points only, the outlier bounds are those of ALL points
  (``createFilterMask``).
* ``color.domain`` over the colours of every shown cell with ``keep`` the points drawn apart from the outlier rule (so the mask comes first).
* ``draw.order`` over the colours of the points drawn (the trace the page sorts), as positions among those points.

A colour that follows the focus without a stored gene, or any ``z`` that the page may fill from a third axis of the embedding, is the page's
decision at open: ``Refused("decided_at_open")``.
"""
import math
import re

import numpy as np

from annzarro.agent.plotspec.reference import page, rows as ref_rows

_MEMO = "cellplot"


def _refused_class():
    """``evaluate.Refused``, imported when needed: ``evaluate`` imports this package, so a module-level import would be circular."""
    from annzarro.agent.plotspec.evaluate import Refused as refused
    return refused


def Refused(*args, **kw):                                              # noqa: N802  (reads as the class at each ``raise``)
    return _refused_class()(*args, **kw)


_DATATABLES_SPECIAL = re.compile(r"[.\[\]()\\]")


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
    """The column a node's source names, over the shown cells."""
    source = node.get("source") or {}
    if source.get("axis") == "genes":
        raise Refused("gene_axis", "A source over genes is not read by the evaluator.")
    return ctx.read_source(source)


# ------------------------------------------------------------------------------------------------ table.filter

def _column_key(source):
    """``getColumnKey`` of the page (utils/column-key.js)."""
    text = f"{source['slot']}_{source.get('key')}_{source.get('column') or 'main'}"
    text = re.sub(r"\s+", "_", text)
    return _DATATABLES_SPECIAL.sub(lambda c: f"␞{ord(c.group(0)):x}␞", text)


def _column_title(source):
    """``getColumnDisplayName`` of the page, for the stored columns an evaluator can read."""
    slot, key, column = source["slot"], source.get("key"), source.get("column")
    if slot in ("obs", "var"):
        return f"{key}"
    if slot in ("obsm", "varm"):
        return f"{key}:{column}"
    if slot in ("obsp", "varp", "layer"):
        return f"{key}: {column}" if column else f"{key}"
    raise Refused("table_column", f"A table column of the type {slot!r} is not read by the evaluator.")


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


def _table_columns(ctx, node):
    """The columns of the table of ``node`` in the order of the document: its ``#column:*`` inputs."""
    panel = node.get("panel")
    out = []
    for node_id in ctx.spec.get("order", []):
        other = _nodes(ctx).get(node_id)
        if other and other.get("panel") == panel and str(other.get("aspect", "")).startswith("column:") and other.get("source"):
            source = other["source"]
            cells, kind = _cells_of(_read(ctx, other))
            out.append({"key": _column_key(source), "title": _column_title(source), "type": kind, "values": cells})
    return out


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
    columns = _table_columns(ctx, node)
    n = len(columns[0]["values"]) if columns else _n_shown(ctx)
    config = step.get("conditions")
    if config and any(c.get("data") == "Cell ID" or c.get("origData") == "_index" for c in _flat(config)):
        raise Refused("table_column", "A condition on the cell ids is not read by the evaluator.")
    rows = ref_rows.table_rows(n, columns, config) if config else np.arange(n, dtype=np.int64)
    return {"rows": rows, "passing": int(rows.size)}


def _flat(group):
    for c in (group or {}).get("criteria") or []:
        if isinstance(c, dict) and "criteria" in c:
            yield from _flat(c)
        elif isinstance(c, dict):
            yield c


# ------------------------------------------------------------------------------------------------ the plot's data

def _plot(ctx, node):
    """What the plot of this node's panel holds (memoised): the points, the colour as drawn, the table, the bounds in drawn units."""
    panel = node["panel"]
    key = (_MEMO, panel)
    if key in ctx.columns:
        return ctx.columns[key]
    made = _make_plot(ctx, panel)
    ctx.columns[key] = made
    return made


def _bound(value, which, log, units, floor):
    """A typed colour bound in the units the plot draws (``restoreColorRange``, ``colorBoundFromData``): data units go to log10 under Log, a
    Min at or below 0 starts at the floor, a Max at or below 0 has none."""
    if value is None or not (log and units == "data") or not math.isfinite(value):
        return value
    if value > 0:
        return math.log10(value)
    if which == "min" and floor:
        return math.log10(floor)
    return None


class _Plot:
    pass


def _colour(ctx, panel, n):
    """``(values float64 over the shown cells, kind 'numerical'|'categorical'|None, log floor or None, the colour node's step)``."""
    node_id, node = _aspect(ctx, panel, "color")
    if node is None:
        return None, None, None, None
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
            values, kind = np.where(np.asarray(column.values) < 0, None, np.asarray(column.values)).astype(object), "categorical"
        elif column.kind in ("bool", "text"):
            values, kind = np.asarray([None if v is None else str(v) for v in column.values.tolist()], dtype=object), "categorical"
        else:
            raise Refused("source_kind", f"A colour of kind {column.kind!r} is not read by the evaluator.")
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
                values, kind = np.where(codes < 0, None, codes).astype(object), "categorical"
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
    return values, kind, floor, step


def _make_plot(ctx, panel):
    m = _Plot()
    m.panel = panel
    m.n = _n_shown(ctx)
    ids = {a: _aspect(ctx, panel, a) for a in ("x", "y", "z", "rows", "mask", "colorScale", "draw")}
    for a in ("x", "y"):
        if ids[a][1] is None:
            raise Refused("decided_at_open", f"The {a} axis is chosen by the page at open.")
    m.axes = [np.asarray(_read(ctx, ids[a][1]).values) for a in ("x", "y")]
    m.z = np.asarray(_read(ctx, ids["z"][1]).values) if ids["z"][1] is not None else None
    for a in m.axes + ([m.z] if m.z is not None else []):
        if len(a) != m.n:
            raise Refused("input_not_ok", "An axis does not cover the shown cells.")
    m.colour, m.kind, m.floor, m.log_step = _colour(ctx, panel, m.n)
    mask_step = _step(ids["mask"][1], "points.drop") or {}
    scale_step = _step(ids["colorScale"][1], "color.domain") or {}
    m.mask_step, m.scale_step = mask_step, scale_step
    m.log = m.floor is not None
    m.units = scale_step.get("units")
    # the table: positions among the shown cells that pass, and whether the plot drops the others
    m.in_table, m.remove = np.ones(m.n, dtype=bool), False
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
    m.three_d = m.z is not None
    if m.z is None and any(k.get("key") == "z" for k in (ids["draw"][1] or {}).get("decided_at_open") or []):
        m.three_d = _third_axis(ctx, ids["x"][1])
    # bounds in drawn units
    m.bounds = {}
    for name, which in (("min", "min"), ("max", "max")):
        m.bounds[name] = _bound(mask_step.get(name), which, m.log, m.units, m.floor)
    m.drawn_min = _bound(scale_step.get("min"), "min", m.log, m.units, m.floor)
    m.drawn_max = _bound(scale_step.get("max"), "max", m.log, m.units, m.floor)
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
    cmin, cmax = m.bounds["min"], m.bounds["max"]
    if hide_out and m.kind == "numerical":                          # createFilterMask: the bounds are those of ALL points
        cmin, cmax = page._outlier_bounds(m.colour, cmin, cmax)

    def run(outliers):
        return page.drawn_points(
            m.axes[0][t_idx], m.axes[1][t_idx], _take(m.z, t_idx), None if m.colour is None else m.colour[t_idx],
            colour_kind=kind or "numerical", hide_nan=hide_nan, hide_outliers=outliers, color_min=cmin, color_max=cmax)

    full, apart = run(hide_out), run(False)
    grey = page.drawn_points(m.axes[0][o_idx], m.axes[1][o_idx], _take(m.z, o_idx)) if o_idx.size else None
    m.mask = np.zeros(m.n, dtype=bool)
    m.mask[t_idx] = full["mask"]
    m.keep = np.zeros(m.n, dtype=bool)
    m.keep[t_idx] = apart["mask"]
    m.counts = {k: full[k] for k in ("drawn", "no_xyz", "no_color", "outliers", "color_nan", "color_outliers")}
    if grey is not None:
        m.counts["drawn"] += grey["drawn"]
        m.counts["no_xyz"] += grey["no_xyz"]
        m.mask_grey = np.zeros(m.n, dtype=bool)
        m.mask_grey[o_idx] = grey["mask"]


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
    low = step.get("min")
    if low is not None and m.log and step.get("units") == "data" and low <= 0 and m.floor:
        low = m.floor                                                  # a Min at or below 0 starts at the floor
    lo, hi = page.color_domain(
        m.colour, color_min=low, color_max=step.get("max"), locked=bool(step.get("locked")), center=bool(step.get("center")),
        hide_outliers=bool(step.get("hide_outliers")), log=m.log, units=step.get("units") or "drawn", first_load=True, keep=m.keep)
    return {"lo": lo, "hi": hi}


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
