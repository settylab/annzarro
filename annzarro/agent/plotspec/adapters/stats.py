"""Adapters of the statistics family: a gene's statistic in each group, the scalings, a one-row section's step, the Cell Count's values.

THE MOMENTS ARE NEVER COMPUTED HERE. No reference function turns raw expression values and groups into moments (``n, sum, sumsq,
n_above, sum_above`` per group): the page and the server do, and the reference starts from them. So every rule below takes the moments
from an input that already holds them in the reference's own structure, and gives None where none does. A node whose moments no input
holds is not computed by the script (the lane that makes the moments, when there is one, hands them over in this form).

A MOMENTS HOLDER is a dict (the value of an input node) with any of these keys:
  "moments": one gene's ``[groups, 5]`` float64 array (or nested lists), or a LIST of such arrays (one per gene row, in row order), or
             a 3-d array ``[rows, groups, 5]``. The reference's own structure (``group_statistic``'s ``moments``).
  "sizes":   the groups' cell counts (``group_statistic``'s ``sizes``); an input of aspect ``axis`` holding what the groups' reference
             returns has it.
  "counted": per group 1 when it counts in the pool (``pooled_reference``'s ``counted``), 0 for a group turned off; absent: all count.
  "pooled":  ``[n, sum, sumsq]`` of every cell a Cell Count's grid counts, or None (``count_measure``'s ``pooled``).

THE MATRIX of a Cell-Gene node (aspect ``matrix``; inputs of aspect ``axis`` and ``section:N``). Its steps are ``stat.*`` then ``scale.*``.
A ``stat.*`` step reads the moments of every input of aspect ``section:N`` (a holder; the rows of section N, in the input order) and the
sizes of any holder (the ``axis``), calls ``group_statistic(stat, moments_of_one_row, sizes)`` for each row and returns the MATRIX VALUE:
  {"values": flat row-major float64 ``rows x groups`` (NaN: no value), "rows": int, "groups": int, "moments": [one ``[groups, 5]``
   array per row] or None, "sizes", "counted", "sections": {"N": [row positions of section N]} or None}.
When the running value already is a matrix value, a later ``stat.*`` step (the node's next channel) reads its moments and replaces
"values". ``stat.count`` reads the sizes only: one row. The params ``layer``, ``gene``, ``clip`` and ``detect_above`` name what the
server read to make the moments (the layer, the gene, the clip of the z-score, the threshold of "above"): they are in the moments handed
over, not an argument of the statistic, so no adapter reads them. A ``scale.*`` step takes the matrix value and returns it with "values"
under the scaling (``group_scaling``; ``z_pooled`` takes each row's ``pooled_reference(moments, counted)``). Its outputs ``lo`` and
``hi`` are the page's legend numbers, not computed here. When a node carries two channels' statistics, the scale applies to the last.

A ONE-ROW SECTION's node (aspect ``set``; input ``matrix``, the matrix value above): the step's tag ``sections`` (a list of section
numbers; absent: all rows) picks the rows. ``row.mean``, ``row.mean_vs_rest``, ``row.mean_expressing``, ``row.sum`` and ``row.sd`` call
``row_step`` (``rows_sum`` for the sum, ``rows_mean`` for the others, the statistic of the same name) over those rows' moments and return
the float64 array of one value per group. ``row.zscore_mean``, ``row.fraction_of_cells`` and ``row.downMean`` call ``group_statistic``
(``zscore_mean``, ``fraction_of_cells``, ``mean``) on the moments of the ONE selected row (the section's score feature: its holder
put that feature's moments there), and ``row.count`` reads the matrix's sizes: each returns the float64 array of one value per group.
Not one row selected (for the three of moments) gives None. ``rows_z`` is not the step of any rule.

WHAT THE PAGE DOES THAT THE SPECIFICATION CANNOT HAND OVER IS A STOP. The adapter raises (the script then writes ``not computed: <node>
(<the stop's name>)`` and the node holds no value) where a Cell-Gene node would otherwise present a number the page draws differently:
  GroupsTurnedOff       a grouping upstream of the node turns a group off with ``visible`` (``only``, or ``except`` naming a group): the page narrows
                        the reply to the groups that are on before every statistic, scaling, row and size, and the moments handed over are not
                        known to be those of the groups left. (A partitioning's own ``unticked``, ``ticked`` and ``levels`` are the server's: the
                        groups adapter gives no groups for them.)
  LevelsChosenOnTheAxis the plot's own cell axis carries a choice of levels (``choice`` of its ``axis`` node: ``ticked``, ``unticked``,
                        ``fixed`` or ``levels``).
  RestOverOffGroups     ``mean_vs_rest`` (the statistic and the row) over a holder whose ``counted`` turns a group off: the rest is every
                        other group, and the moments hold the groups that are off too.
  ZScaleUnderZScore     a ``scale.z_groups`` or ``scale.z_pooled`` in a node that has a ``stat.zscore_mean`` step: the page's normaliser deletes
                        a z Scale under the z-score mean colour (``scalingGrade``). The steps do not name their channel, so a z-score mean on the size
                        channel stops it as well.
  GroupingThreshold     the grouping that makes the groups sets ``detect_above`` (or ``clip`` for ``zscore_mean``) and the statistic's own step sets
                        none: the page's statistic inherits the grouping's value, and the step does not say so.
The stops are read through ``ctx["spec"]``, from the node's inputs up to the groups; a specification with no such node (or none at all) is
no stop. A group turned off through ``counted`` of a holder is the reference's own parameter and stays: ``z_pooled`` leaves it out of the pool.

THE CELL COUNT's values (aspect ``values``): ``count.share:<base>`` takes the input ``counts`` (what ``cell_grid`` returns: ``counts``
and ``shape``) and the names of the table's inputs from the node that made it (its inputs of aspect ``factor:x``, ``factor:split``,
``factor:y``, in order, read through the specification), calls ``count_share(counts, axes, base)`` and returns the float64 array of
one share per table row. ``count.stat``, ``count.fraction_of_total`` and ``count.zscore`` take the input ``counts`` and the input
``measure``, a holder with "moments" (``[rows, 5]``, one per table row, in the counts' order) and "pooled", call
``count_measure(moments, pooled, stat)`` and return the float64 array of one value per table row. ``count.stat`` reads ``stat`` (None:
``mean``); the other two rules ARE their statistic (``fraction_of_total``, ``zscore``), so their ``stat`` param is not read. The
``threshold`` param (the "above" of the measure) is in the moments handed over. A ``measure`` that is a raw column (no moments) gives None.
"""
import numpy as np

_STAT = {"stat.zscore_mean": "zscore_mean", "stat.mean": "mean", "stat.mean_vs_rest": "mean_vs_rest",
         "stat.fraction_of_cells": "fraction_of_cells", "stat.mean_expressing": "mean_expressing", "stat.sum": "sum", "stat.sd": "sd",
         "stat.count": "count"}
_SCALING = {"scale.none": "none", "scale.var": "var", "scale.group": "group", "scale.z_groups": "z_groups", "scale.z_pooled": "z_pooled"}
#: (the step of row_step, the statistic) of each rule that combines gene rows
_ROWS = {"row.mean": ("rows_mean", "mean"), "row.mean_vs_rest": ("rows_mean", "mean_vs_rest"),
         "row.mean_expressing": ("rows_mean", "mean_expressing"), "row.sum": ("rows_sum", "sum"), "row.sd": ("rows_mean", "sd")}
#: the statistic of each rule that reads one row's moments with group_statistic
_ONE_ROW = {"row.zscore_mean": "zscore_mean", "row.fraction_of_cells": "fraction_of_cells", "row.downMean": "mean"}
_SHARE_BASE = {"count.share:all": "all", "count.share:x": "x", "count.share:split": "split", "count.share:row": "row",
               "count.share:column": "column", "count.share:total": "total"}
_MEASURE_STAT = {"count.fraction_of_total": "fraction_of_total", "count.zscore": "zscore"}

NEEDS = {
    "stat.zscore_mean@1": ("axis", "section"),
    "stat.mean@1": ("axis", "section"),
    "stat.mean_vs_rest@1": ("axis", "section"),
    "stat.fraction_of_cells@1": ("axis", "section"),
    "stat.mean_expressing@1": ("axis", "section"),
    "stat.sum@1": ("axis", "section"),
    "stat.sd@1": ("axis", "section"),
    "stat.count@1": ("axis",),
    "scale.none@1": (),
    "scale.var@1": (),
    "scale.group@1": (),
    "scale.z_groups@1": (),
    "scale.z_pooled@1": (),
    "row.mean@1": ("matrix",),
    "row.mean_vs_rest@1": ("matrix",),
    "row.mean_expressing@1": ("matrix",),
    "row.sum@1": ("matrix",),
    "row.sd@1": ("matrix",),
    "row.zscore_mean@1": ("matrix",),
    "row.fraction_of_cells@1": ("matrix",),
    "row.count@1": ("matrix",),
    "row.downMean@1": ("matrix",),
    "count.share:all@1": ("counts",),
    "count.share:x@1": ("counts",),
    "count.share:split@1": ("counts",),
    "count.share:row@1": ("counts",),
    "count.share:column@1": ("counts",),
    "count.share:total@1": ("counts",),
    "count.stat@1": ("counts", "measure"),
    "count.fraction_of_total@1": ("counts", "measure"),
    "count.zscore@1": ("counts", "measure"),
}


class GroupsTurnedOff(Exception):
    """A grouping upstream turns a group off, which the page narrows the reply to (the module docstring)."""


class LevelsChosenOnTheAxis(Exception):
    """The plot's own cell axis carries a choice of levels."""


class RestOverOffGroups(Exception):
    """A mean versus the rest over a holder that turns a group off."""


class ZScaleUnderZScore(Exception):
    """A z Scale beside a z-score mean statistic, which the page deletes."""


class GroupingThreshold(Exception):
    """The grouping sets a threshold or clip the statistic inherits on the page."""


#: the aspects (before ':') the walk from a Cell-Gene node to its groups follows; the sections' genes and the rows do not lead there
_UPSTREAM = ("axis", "matrix", "groups", "factor")
_LEVEL_CHOICE = ("ticked", "unticked", "fixed", "levels")
#: the statistic or row rule (without its version) -> (the grouping's setting its statistic inherits)
_INHERITED = {"stat.fraction_of_cells": "detect_above", "stat.mean_expressing": "detect_above", "stat.zscore_mean": "clip",
              "row.fraction_of_cells": "detect_above", "row.mean_expressing": "detect_above", "row.zscore_mean": "clip"}


def _nodes(ctx):
    return (ctx.get("spec") or {}).get("nodes") or {}


def _upstream(ctx):
    """The nodes the node reads, through its inputs of the aspects of ``_UPSTREAM`` and theirs, in the order found (the node itself not)."""
    nodes, found, todo = _nodes(ctx), [], list((ctx.get("node") or {}).get("inputs") or [])
    seen = set(todo)
    while todo:
        name = todo.pop(0)
        node = nodes.get(name)
        if node is None or _base(node.get("aspect", "")) not in _UPSTREAM:
            continue
        found.append(node)
        for source in node.get("inputs") or []:
            if source not in seen:
                seen.add(source)
                todo.append(source)
    return found


def _off_by_visible(visible):
    """Whether a grouping's ``visible`` turns a group off, as the page reads it: ``only`` always does, ``except`` when it names a group."""
    if not isinstance(visible, dict):
        return False
    if visible.get("mode") == "only":
        return True
    return visible.get("mode") == "except" and bool(visible.get("keys"))


def _stop_on_narrowing(ctx):
    """Raise where a grouping or the plot's cell axis turns a group or a level off (the module docstring)."""
    for node in _upstream(ctx):
        if any(node.get("choice", {}).get(k) for k in _LEVEL_CHOICE):
            raise LevelsChosenOnTheAxis("the cell axis keeps only some levels")
        for step in node.get("steps") or []:
            if str(step.get("rule", "")).startswith("groups.build@") and _off_by_visible(step.get("visible")):
                raise GroupsTurnedOff("a grouping turns a group off")


def _own_setting(ctx, step, setting):
    """Whether the statistic of ``step`` names ``setting`` itself: a statistic step by its own param, a row step by the matrix step of its statistic."""
    rule = _rule(step)
    if rule.startswith("stat."):
        return step.get(setting) is not None
    for source in (ctx.get("node") or {}).get("inputs") or []:
        node = _nodes(ctx).get(source)
        if node is not None and _base(node.get("aspect", "")) == "matrix":
            return any(s.get(setting) is not None for s in node.get("steps") or [] if _rule(s) == "stat." + rule.split(".", 1)[1])
    return False


def _stop_on_inherited(ctx, step):
    """Raise where the grouping sets the threshold (or clip) the statistic reads and the statistic names none."""
    setting = _INHERITED.get(_rule(step))
    if setting is None or _own_setting(ctx, step, setting):
        return
    nodes = _nodes(ctx)
    panels = {n.get("panel") for n in _upstream(ctx) if any(str(s.get("rule", "")).startswith("groups.build@") for s in n.get("steps") or [])}
    for node in nodes.values():
        if node.get("panel") in panels and (node.get("settings") or {}).get(setting) is not None:
            raise GroupingThreshold("the grouping sets " + setting)


def _stop_on_page(ctx, step):
    _stop_on_narrowing(ctx)
    _stop_on_inherited(ctx, step)


def _stop_on_off_rest(counted):
    if counted is not None and any(not c for c in counted):
        raise RestOverOffGroups("a group is off in the pool the rest is taken from")


def _rule(step):
    """The rule of a step without its version: ``stat.mean@1`` is ``stat.mean``."""
    return str(step["rule"]).split("@")[0]


def _base(aspect):
    return str(aspect).split(":")[0]


def _picked(inputs, ctx, base):
    """``[(position, input value, aspect)]`` of the inputs whose aspect (before ':') is ``base``."""
    return [(i, v, ctx["aspects"][i]) for i, v in enumerate(inputs) if _base(ctx["aspects"][i]) == base]


def _is_matrix(value):
    return isinstance(value, dict) and "values" in value and "groups" in value and "rows" in value


def _holds(value):
    return isinstance(value, dict) and ("moments" in value or "sizes" in value)


def _rows_of(moments):
    """The list of one ``[groups, 5]`` float64 array per gene row in what a holder calls "moments"."""
    if isinstance(moments, (list, tuple)) and moments and all(np.ndim(m) == 2 for m in moments):
        return [np.asarray(m, dtype=np.float64) for m in moments]
    a = np.asarray(moments, dtype=np.float64)
    return [np.asarray(m, dtype=np.float64) for m in a] if a.ndim == 3 else [a.reshape(-1, 5)]


def _gather(value, inputs, ctx):
    """``(moments rows, sizes, counted, sections)`` of the running matrix value or of the holders among the inputs; None when an input the
    matrix reads (``axis``, ``section``) is None."""
    if _is_matrix(value):
        return (list(value["moments"]) if value.get("moments") is not None else [], value.get("sizes"), value.get("counted"), value.get("sections"))
    if any(v is None and _base(ctx["aspects"][i]) in ("axis", "section") for i, v in enumerate(inputs)):
        return None
    rows, sizes, counted, sections = [], None, None, {}
    for i, v in enumerate(inputs):
        if not _holds(v):
            continue
        if sizes is None and v.get("sizes") is not None:
            sizes = v["sizes"]
        if counted is None and v.get("counted") is not None:
            counted = v["counted"]
        if v.get("moments") is not None:
            held = _rows_of(v["moments"])
            aspect = ctx["aspects"][i]
            if _base(aspect) == "section" and ":" in aspect:
                sections[aspect.split(":", 1)[1]] = list(range(len(rows), len(rows) + len(held)))
            rows.extend(held)
    return rows, sizes, counted, (sections or None)


def _statistic(function, value, step, inputs, ctx):
    _stop_on_page(ctx, step)
    stat = _STAT[_rule(step)]
    got = _gather(value, inputs, ctx)
    if got is None:
        return None
    rows, sizes, counted, sections = got
    if stat == "mean_vs_rest":
        _stop_on_off_rest(counted)
    if stat == "count":
        if sizes is None:
            return None
        columns = [function("count", None, sizes)]
    elif not rows:
        return None
    else:
        columns = [function(stat, m, sizes) for m in rows]
    flat = np.concatenate(columns)
    return {"values": flat, "rows": len(columns), "groups": int(columns[0].size), "moments": rows or None, "sizes": sizes,
            "counted": counted, "sections": sections}


def _scaling(function, value, step, inputs, ctx):
    scaling = _SCALING[_rule(step)]
    _stop_on_narrowing(ctx)
    if scaling in ("z_groups", "z_pooled") and any(_rule(s) == "stat.zscore_mean" for s in (ctx.get("node") or {}).get("steps") or []):
        raise ZScaleUnderZScore("the page deletes a z Scale under the z-score mean")
    if not _is_matrix(value):
        return None
    references = None
    if scaling == "z_pooled":
        if not value.get("moments"):
            return None
        pooled = ctx["refs"]["pooled_reference"]
        references = [pooled(m, value.get("counted")) for m in value["moments"]]
    scaled = function(value["values"], value["rows"], value["groups"], scaling, references)
    return {**value, "values": scaled}


def _matrix_of(value, inputs, ctx):
    """The matrix value of the input of aspect ``matrix`` (or the running value when it is one); None when there is none."""
    for _, v, _ in _picked(inputs, ctx, "matrix"):
        return v if _is_matrix(v) else None
    return value if _is_matrix(value) else None


def _selected(matrix, step):
    """The moments of the rows of the sections the step names (all rows when it names none or the matrix has no section)."""
    moments = matrix.get("moments")
    if moments is None:
        return None
    named, sections = step.get("sections"), matrix.get("sections")
    if named is None or sections is None:
        return list(moments)
    return [moments[r] for s in named for r in sections.get(str(s), [])]


def _combine(function, value, step, inputs, ctx):
    _stop_on_page(ctx, step)
    matrix = _matrix_of(value, inputs, ctx)
    if matrix is None:
        return None
    if _rule(step) == "row.mean_vs_rest":
        _stop_on_off_rest(matrix.get("counted"))
    rows = _selected(matrix, step)
    if not rows:
        return None
    how, stat = _ROWS[_rule(step)]
    return function(how, stat, rows, matrix["groups"])


def _one_row(function, value, step, inputs, ctx):
    _stop_on_page(ctx, step)
    matrix = _matrix_of(value, inputs, ctx)
    if matrix is None:
        return None
    rows = _selected(matrix, step)
    if rows is None or len(rows) != 1:
        return None
    return function(_ONE_ROW[_rule(step)], rows[0], matrix.get("sizes"))


def _sizes_only(function, value, step, inputs, ctx):
    _stop_on_page(ctx, step)
    matrix = _matrix_of(value, inputs, ctx)
    if matrix is None or matrix.get("sizes") is None:
        return None
    return function("count", None, matrix["sizes"])


def _axes_of(counts, inputs, ctx):
    """``[{"input": name, "levels": n}]`` of the table that made ``counts``: the names are the aspects (``factor:x``) of the inputs of the node
    that made it, read through the specification; None when they cannot be read or do not fit the grid's shape."""
    nodes = (ctx.get("spec") or {}).get("nodes") or {}
    ids = (ctx.get("node") or {}).get("inputs") or []
    shape = counts.get("shape")
    if shape is None:
        return None
    for i, _, _ in _picked(inputs, ctx, "counts"):
        made = nodes.get(ids[i]) if i < len(ids) else None
        if made is None:
            return None
        names = []
        for source in made.get("inputs", []):
            base, _, name = str(source).split("#", 1)[-1].partition(":")
            if base in ("factor", "column") and name:
                names.append(name)
        if len(names) != len(shape):
            return None
        return [{"input": n, "levels": int(k)} for n, k in zip(names, shape)]
    return None


def _share(function, value, step, inputs, ctx):
    held = _picked(inputs, ctx, "counts")
    if not held or not isinstance(held[0][1], dict) or held[0][1].get("counts") is None:
        return None
    counts = held[0][1]
    axes = _axes_of(counts, inputs, ctx)
    if axes is None:
        return None
    return function(counts["counts"], axes, _SHARE_BASE[_rule(step)])


def _measure(function, value, step, inputs, ctx):
    counted = _picked(inputs, ctx, "counts")
    measure = _picked(inputs, ctx, "measure")
    if not counted or not measure or counted[0][1] is None:
        return None
    held = measure[0][1]
    if not isinstance(held, dict) or held.get("moments") is None:
        return None
    rule = _rule(step)
    stat = _MEASURE_STAT[rule] if rule in _MEASURE_STAT else (step.get("stat") or "mean")
    pooled = held.get("pooled")
    return function(held["moments"], None if pooled is None else tuple(pooled), stat)


ADAPTERS = {
    "stat.zscore_mean@1": _statistic,
    "stat.mean@1": _statistic,
    "stat.mean_vs_rest@1": _statistic,
    "stat.fraction_of_cells@1": _statistic,
    "stat.mean_expressing@1": _statistic,
    "stat.sum@1": _statistic,
    "stat.sd@1": _statistic,
    "stat.count@1": _statistic,
    "scale.none@1": _scaling,
    "scale.var@1": _scaling,
    "scale.group@1": _scaling,
    "scale.z_groups@1": _scaling,
    "scale.z_pooled@1": _scaling,
    "row.mean@1": _combine,
    "row.mean_vs_rest@1": _combine,
    "row.mean_expressing@1": _combine,
    "row.sum@1": _combine,
    "row.sd@1": _combine,
    "row.zscore_mean@1": _one_row,
    "row.fraction_of_cells@1": _one_row,
    "row.count@1": _sizes_only,
    "row.downMean@1": _one_row,
    "count.share:all@1": _share,
    "count.share:x@1": _share,
    "count.share:split@1": _share,
    "count.share:row@1": _share,
    "count.share:column@1": _share,
    "count.share:total@1": _share,
    "count.stat@1": _measure,
    "count.fraction_of_total@1": _measure,
    "count.zscore@1": _measure,
}
