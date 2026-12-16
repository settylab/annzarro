"""Evaluators of the family grids: the Cell Count's binning, its grid, the values and colour range read from it, the bars, the order of levels, the
regions of a set plot and the density's bandwidth (see the package docstring).

Server math is the product's own: the grid is ``cell_grid.compute`` run on the body ``plotspec.requests.grid_request`` makes from the stored
configuration (``_grids_context``), the edges of a binning are ``core.binning.edges`` over the column and its counters ``core.binning.assign``.
The page's math is the reference function of the rule (``plotspec/reference``), which the lane-9 tests hold equal to the page, fed with that grid.

Not computed, and said: the order of sets by name (the page's collator: ``Refused('needs_page')``), the names of a set plot's sets (a label the page
makes), the two bandwidths of a 2D density (the registry's outputs hold one), and ``edges_within: kept`` (it needs the factors above).
"""
import numpy as np

from annzarro.agent.plotspec import requests as rq
from annzarro.agent.plotspec.evaluators import _grids_context as gc
from annzarro.agent.plotspec.reference import bins as RB
from annzarro.agent.plotspec.reference import counts as RC
from annzarro.agent.plotspec.reference import stats as RS
from annzarro.core import binning as bn
from annzarro.core import cell_grid
from annzarro.core import group_features as gf

_RULE_FIELDS = ("bins", "thresholds", "zero_bin", "range", "outside", "edges_from", "edges_within")


def _refused(reason, message=None):
    return gc.refused(reason, message)


# ------------------------------------------------------------------------------------------------------------------------ binning

def _edges_rows(edges_from):
    """The cells the edges are taken from: the cells shown (``"shown"``) or every cell (``"all"``, ``None``)."""
    return "shown" if edges_from == "shown" else None


def _wire_binning(ctx, node, step, method):
    """The recipe as the product receives it, and the axis limit of its bins.

    A Count panel's recipe is the one ``planGrid`` sends for that input (the density's own bins, the count plot's default bins); any other panel's is
    the step's, with what the step leaves unset left to the product's defaults.
    """
    panel, name = node.get("panel"), str(node.get("aspect", "")).partition(":")[2]
    config = ctx.config(panel)
    if config.get("mode") in rq._MODES and not config.get("partitionings"):
        config = gc.config_of(ctx, panel)
        inputs = gc.inputs_of(config)
        part = (config.get("value") or {}).get("factor") if name == "factor" else config.get(name)
        if name in inputs and part and part.get("source"):
            limit = cell_grid._axis_limit(rq._MODES[config["mode"]]["wire"], inputs.index(name)) or gf.grid_cells()
            stored = {**(part.get("binning") or {}), "method": method}
            prepared = rq._prepared({**part, "binning": stored}, config["mode"], name, True)
            return rq._effective_binning(prepared["binning"], "shown"), limit
    recipe = {"method": method, **{k: step[k] for k in _RULE_FIELDS if step.get(k) is not None}}
    return recipe, bn.BINS_MAX


def _bin(method, declared):
    """The function of ``bin.<method>``: ``declared`` names the outputs the rule has."""
    def evaluate(ctx, node_id, node, step):
        recipe, limit = _wire_binning(ctx, node, step, method)
        if recipe.get("edges_within") == "kept":
            raise _refused("not_supported", "edges_within kept reads the factors above this one.")
        try:
            binning = bn.parse(recipe, numeric=True, max_bins=limit, edges_default="shown")
            source = node["source"]
            if method == "manual":
                edges = bn.edges(lambda: [], binning)
            else:
                over = ctx.read_source(source, rows=_edges_rows(binning.edges_from)).values
                edges = bn.edges(lambda: [np.asarray(over, dtype=np.float64)], binning)
            shown = np.asarray(ctx.read_source(source).values, dtype=np.float64)
            counters = bn.Counts()
            levels = bn.assign(shown, edges, counters)
        except bn.BinningError as e:
            raise _refused(e.reason, e.message) from e
        except ValueError as e:
            raise _refused("bad_binning", str(e)) from e
        made = {"edges": edges.edges, "outside": counters.n_below + counters.n_above}
        if edges.range_used is not None:
            made["lo"], made["hi"] = edges.range_used
        if method == "log":
            made["not_positive"] = counters.n_not_positive
        if method == "equal_count":
            made["bins_made"] = edges.n_bins
        if method == "categories":
            made = {"levels": [RB.value_text(v) for v in edges.edges],
                    "counts": np.bincount(levels[levels != bn.NO_LEVEL], minlength=edges.n_levels)}
        return {k: v for k, v in made.items() if k in declared}
    return evaluate


# ------------------------------------------------------------------------------------------------------------------------ the grid

def grid_counts(ctx, node_id, node, step):
    g = gc.grid_of(ctx, node["panel"])
    return {"counts": g.counts, "cells_counted": g.result.n_counted, "cells_shown": g.n_shown}


def count_count(ctx, node_id, node, step):
    g = gc.grid_of(ctx, node["panel"])
    return {"counts": g.counts, "cells_counted": g.result.n_counted}


def _measure_stat(step):
    return step.get("stat")


def count_measure(ctx, node_id, node, step):
    g = gc.grid_of(ctx, node["panel"])
    if g.moments is None:
        raise _refused("no_measure", "The grid has no measure.")
    values = RS.count_measure(g.moments, g.pooled, _measure_stat(step))
    return {"values": np.asarray(values, dtype=np.float64).reshape(g.shape)}


def _share_base(step):
    return str(step["rule"]).partition("@")[0].partition(":")[2] or step.get("base")


def count_share(ctx, node_id, node, step):
    g = gc.grid_of(ctx, node["panel"])
    return {"shares": RS.count_share(g.counts.reshape(-1), g.table_axes, _share_base(step)).reshape(g.shape)}


def _factor_table(counts, n_levels):
    """The grid as rows by levels of the factor (the factor is the last axis)."""
    return counts.reshape(-1, n_levels)


def count_top_level(ctx, node_id, node, step):
    g = gc.grid_of(ctx, node["panel"])
    if not g.inputs or g.inputs[-1] != "factor":
        raise _refused("not_applicable", "The grid has no factor to sum away.")
    levels = list(g.axes[-1]["levels"])
    table = _factor_table(g.counts, len(levels))
    cells = [(r, f, int(table[r, f])) for r in range(table.shape[0]) for f in range(table.shape[1])]
    made = RC.count_top_level(cells, table.shape[0], len(levels), levels)
    return {k: made[k] for k in ("levels", "level", "share", "held")}


# ------------------------------------------------------------------------------------------------------------------------ the colour range

def _drawn_values(ctx, node):
    """The values the colour scale is drawn over: what the nodes this one reads made (a statistic or a share), else the counts."""
    for source in node.get("inputs") or []:
        made = ctx.raw.get(source) or {}
        for outputs in made.values():
            for name in ("values", "shares"):
                if outputs.get(name) is not None:
                    return np.asarray(outputs[name], dtype=np.float64)
    for source in node.get("inputs") or []:
        counts = (ctx.raw.get(source) or {}).get("grid.counts", {}).get("counts")
        if counts is not None:
            return np.asarray(counts, dtype=np.float64)
    return None


def _diverging(step):
    """A z-score colour is diverging: ``value.kind`` measure and ``measure.stat`` zscore (a count colour is not, even in a 3D height)."""
    return step.get("kind") == "measure" and step.get("stat") == "zscore"


def count_range(ctx, node_id, node, step):
    values = _drawn_values(ctx, node)
    finite = None if values is None else values[np.isfinite(values)]
    data_range = None if finite is None or not finite.size else [float(finite.min()), float(finite.max())]
    diverging = _diverging(step)
    mode = "3d" if step.get("view") == "3d" else step.get("mode")
    made = RC.count_range(step.get("min"), step.get("max"), step.get("center"), mode=mode, diverging=diverging, data_range=data_range)
    return made                        # a bound the page writes none for is null: the scale is automatic there


# ------------------------------------------------------------------------------------------------------------------------ bars, order, regions

def _arrangement(step):
    return step.get("arrangement")


def bar_height(ctx, node_id, node, step):
    g = gc.grid_of(ctx, node["panel"])
    config = g.config
    measure = config.get("measure")
    height = step.get("height") if config.get("view") == "3d" else None
    values = RC.bar_height(g.counts.reshape(-1), g.table_axes, None if g.moments is None else g.moments.reshape(-1), g.pooled,
                           value=config.get("value"), measure_stat=measure.get("stat") if measure else None, height=height,
                           arrangement=_arrangement(step), mode=config["mode"])
    return {} if values is None else {"values": np.asarray(values, dtype=np.float64).reshape(g.shape)}


def _is_sets(config):
    return bool(rq._MODES[config["mode"]].get("sets"))


def _set_order_of(config):
    order = config.get("setOrder")
    return order if isinstance(order, dict) else None


def _group_order(ctx, node, step):
    """The groups of a Cell-Gene plot in the order it draws them with nothing clustered: ``kind="groups"`` over the grouping the node reads."""
    for source in node.get("inputs") or []:
        built = (ctx.raw.get(source) or {}).get("groups.build")
        if built and built.get("sizes") is not None and built.get("groups") is not None:
            names, sizes = list(built["groups"]), [int(n) for n in built["sizes"]]
            collected = [name == "@small" for name in names]
            made = RC.level_order("groups", sizes=sizes, collected=collected, base=None, sort_groups=bool(step.get("sort_groups")), names=names)
            return {"levels": made["levels"]}
    raise _refused("input_not_ok", "The grouping this plot reads made no groups.")


def _reverse(step):
    return bool(step.get("reverse"))


def level_order(ctx, node_id, node, step):
    if ctx.config(node.get("panel")).get("mode") not in rq._MODES:
        return _group_order(ctx, node, step)
    g = gc.grid_of(ctx, node["panel"])
    config = g.config
    if _is_sets(config):
        by = (_set_order_of(config) or {}).get("by")
        if by == "name":
            raise _refused("needs_page", "The order of sets by name is the page's collator.")
        raise _refused("needs_page", "A set plot's set names are labels the page makes.")
    levels = list(g.axes[0]["levels"])
    stride = int(np.prod(g.shape[1:], dtype=np.int64))
    level_of_row = [(r // stride) % len(levels) for r in range(int(np.prod(g.shape, dtype=np.int64)))]
    heights = (ctx.raw.get(node_id) or {}).get("bar.height", {}).get("values")
    values = np.asarray(heights if heights is not None else g.counts, dtype=np.float64).reshape(-1).tolist()
    made = RC.level_order("axis", levels=levels, listed=None, level_of_row=level_of_row, values=values, sort=step.get("sort"), reverse=_reverse(step))
    return {"levels": made["levels"]}


def _sets_mode(config):
    return config["mode"]


def set_regions(ctx, node_id, node, step):
    g = gc.grid_of(ctx, node["panel"])
    config = g.config
    if not _is_sets(config):
        return {}
    if (_set_order_of(config) or {}).get("by") == "name":
        raise _refused("needs_page", "The order of sets by name is the page's collator.")
    order = gc.sets_order(config)
    axes = [{"set": order[i], "levels": list(a["levels"])} for i, a in enumerate(g.axes)]
    made = RC.set_regions(g.counts.reshape(-1).tolist(), axes, g.n_shown, mode=_sets_mode(config), set_order=_set_order_of(config), sort=config.get("sort"),
                          top=step.get("top"), min_size=step.get("min_size"), sort_reverse=config.get("sortReverse") is True)
    return {"region_sizes": made["region_sizes"], "in_no_set": made["in_no_set"]}


def _adjust(step):
    return step.get("adjust") if step.get("adjust") is not None else 1.0


def density_kde(ctx, node_id, node, step):
    g = gc.grid_of(ctx, node["panel"])
    config = g.config
    if config["mode"] not in ("density", "density2d"):
        return {}
    if config["mode"] == "density2d":
        raise _refused("not_computed", "A 2D density has two bandwidths; the registry's outputs hold one.")
    ix = g.inputs.index("x")
    info = g.axes[ix]
    pre = info.get("density")
    if not pre:
        return {}
    lo, hi = pre["range"]
    step_size = (hi - lo) / int(info["bins_made"])
    adjust = _adjust(step)
    h = RC.bandwidth_of(pre["sigma"], pre["n"], 1, adjust, step_size)["h"]
    made = {"n": pre["n"], "sigma": pre["sigma"], "bandwidth": h}
    if not info.get("degenerate"):
        along = np.moveaxis(g.counts, ix, -1)
        lines = along.reshape(-1, along.shape[-1])
        sizes = [float(line.sum()) for line in lines]
        everyone = sum(sizes)
        smooth = [RC.density_smooth(line, step_size, h) for line in lines]
        if step.get("scale") == "size" and everyone > 0:
            smooth = [f * (size / everyone) for f, size in zip(smooth, sizes)]
        made["density"] = np.stack(smooth)
    return made


EVALUATORS = {
    "bin.equal_width": _bin("equal_width", ("edges", "lo", "hi", "outside")),
    "bin.equal_count": _bin("equal_count", ("edges", "bins_made", "outside")),
    "bin.log": _bin("log", ("edges", "lo", "hi", "not_positive", "outside")),
    "bin.manual": _bin("manual", ("edges",)),
    "bin.categories": _bin("categories", ("levels", "counts")),
    "grid.counts": grid_counts,
    "count.count": count_count,
    "count.stat": count_measure,
    "count.fraction_of_total": count_measure,
    "count.zscore": count_measure,
    **{f"count.share:{base}": count_share for base in RS.SHARE_BASES},
    "count.top_level": count_top_level,
    "count.range": count_range,
    "bar.height": bar_height,
    "order.levels": level_order,
    "sets.regions": set_regions,
    "density.kde": density_kde,
}
