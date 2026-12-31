"""What the evaluators of the Cell Count share: the request context of a panel, the grid the product computes for it, and the axes of its table.

The grid is the product's own: the body is made by ``plotspec.requests.grid_request`` from the stored configuration and a context built here
from the store and the earlier nodes (the module docstring of ``requests`` lists its keys), then ``cell_grid.parse_request``, ``plan`` and
``compute`` run in process as ``server/routes/cell_groups.py`` runs them, over the cells shown. One grid is computed for a panel and kept on the
evaluation's context, whichever rule of the panel asks first.

A grouping that is an axis brings what the page makes of it (``_grouping_page``): its display order (the base order of the axis and the empty
groups the table pads), the groups its stored ``visible`` turns off (left out of every count) and its stored ``detect_above``, the threshold of
a gene measure over its groups. Those three are read here as the page reads them; a stored order the port does not model is refused.
"""
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

import numpy as np

from annzarro.agent.plotspec import requests as rq
from annzarro.agent.plotspec.evaluators import _grouping_page as gp
from annzarro.core import cell_grid, cell_sources, gene_score

_STATE = "_grids_state"
# the three sources that are no stored column, by the roles ``requests`` found them by (a table has a ``ref``, a grouping no column)
_TABLE, _GROUP = rq._TABLE, rq._GROUP
_SCORE = next(t for t in cell_sources.NOT_STORED if t not in (_TABLE, _GROUP))


def refused(reason, message=None, limit=None):
    """``evaluate.Refused`` (imported late: ``evaluate`` imports the evaluators)."""
    from annzarro.agent.plotspec.evaluate import Refused
    return Refused(reason, message, limit)


def config_of(ctx, panel):
    config = ctx.config(panel)
    if not config or "mode" not in config:
        config = {**config, "mode": config.get("mode") or "bar"}
    return config


def inputs_of(config):
    """The names of the table's inputs in the order the page sends them (``planGrid``): x, y, split, then the factor of a most-frequent-level colour."""
    spec = rq._MODES[config["mode"]]
    if spec.get("sets"):
        return ["sets"] * len(config.get("sets") or [])
    names = [i for i in rq._INPUTS if spec.get(i) and config.get(i) and not (i == "split" and not rq._split_used(config))]
    value = config.get("value")
    if value and value["kind"] == "top_level" and config["mode"] in rq._TOP_LEVEL:
        names.append("factor")
    return names


def sets_order(config):
    """For each axis of a set plot's table, the position of its set in the configuration (the page sends the sets in a canonical order)."""
    sets = config.get("sets") or []
    members = [rq._member_on_wire(s) for s in sets]
    import json
    wire = [json.dumps([s["source"], members[i]], sort_keys=True, separators=(",", ":"), ensure_ascii=False) for i, s in enumerate(sets)]
    return sorted(range(len(sets)), key=lambda i: (wire[i], i))


# ------------------------------------------------------------------------------------------------------------------------ the request context

def _typed(source):
    return {"slot": source.get("type"), "key": source.get("key"), "column": source.get("column")}


def _sources(config):
    """Every source a configuration reads, in the page's order: the inputs, the sets, the factor, the measure."""
    found = []
    spec = rq._MODES[config["mode"]]
    for name in rq._INPUTS:
        if spec.get(name) and config.get(name):
            found.append(config[name]["source"])
    for s in config.get("sets") or []:
        found.append(s["source"])
    value = config.get("value") or {}
    if value.get("kind") == "top_level" and value.get("factor"):
        found.append(value["factor"]["source"])
    if config.get("measure"):
        found.append(config["measure"]["source"])
    return found


def _table_cells(ctx, key):
    """A table panel's passing cells as the request wants them, ``{length, rows}`` over the cells shown."""
    for node_id, node in ctx.spec["nodes"].items():
        if node.get("panel") == key:
            made = ctx.result(node_id, "table.filter")
            if made is not None and made.get("rows") is not None:
                length = ctx.spec["dataset"]["n_obs"] if ctx.rows is None else int(np.asarray(ctx.rows).size)
                return {"length": int(length), "rows": np.asarray(made["rows"], dtype=np.int64)}
    raise refused("input_not_ok", f"The table {key} has no rows to give.")


def _level_count(column):
    if column.kind == "category":
        return len(column.categories)
    if column.kind == "bool":
        return 2
    return int(len(np.unique(column.values))) if column.values.size else 0


def request_context(ctx, config):
    """The context of ``requests.grid_request`` for ``config``: what the page's own functions would answer about each source."""
    out: Dict[str, Any] = {"subset": None, "numeric": [], "levels": {}, "source_levels": {}, "tables": {}, "inline": {}, "off": {}, "thresholds": {}, "pages": {}}
    queue = list(_sources(config))
    seen = set()
    while queue:
        source = queue.pop(0)
        sid = rq.source_id(source)
        if sid in seen:
            continue
        seen.add(sid)
        kind = source.get("type")
        if kind == _TABLE:
            out["tables"][sid] = _table_cells(ctx, source["key"])
        elif kind == _GROUP:
            grouping = ctx.config(source["key"])
            if not grouping or "partitionings" not in grouping:
                raise refused("input_not_ok", f"The grouping {source['key']} is not in the document.")
            out["inline"][sid] = {"grouping": grouping}
            page = out["pages"][sid] = gp.page_grouping(ctx, source["key"])
            out["off"][sid] = {"off": page["off"], "total": len(page["order"])}
            above = grouping.get("detect_above")
            if isinstance(above, (int, float)) and not isinstance(above, bool) and np.isfinite(above):
                out["thresholds"][sid] = above
            queue.extend(p["source"] for p in grouping["partitionings"])
        elif kind == _SCORE:
            out["numeric"].append(sid)
            recipe = {k: v for k, v in ctx.config(source["key"]).items() if k not in ("id", "title")}
            out["inline"][sid] = {"recipe": recipe}
        else:
            column = ctx.read_source(_typed(source))
            if column.kind == "number":
                out["numeric"].append(sid)
            else:
                out["levels"][sid] = out["source_levels"][sid] = _level_count(column)
    return out


# ------------------------------------------------------------------------------------------------------------------------ the grid

@dataclass
class Grid:
    """The product's grid for one panel: the request it was made from, its reply and the arrays the rules read."""
    panel: str
    config: Dict[str, Any]
    body: Dict[str, Any]
    inputs: List[str]
    result: Any
    n_shown: int
    axes: List[Dict[str, Any]]                    # each axis's reply (``levels``, ``edges``, ...)
    shape: tuple
    counts: np.ndarray                            # uint32, in the shape of the axes
    moments: Optional[np.ndarray] = None          # float64 (cells, 5) or None
    pooled: Optional[tuple] = None
    table_axes: List[Dict[str, Any]] = field(default_factory=list)   # ``[{"input": "x", "levels": 3}]``, the grid's own axes
    pages: List[Optional[Dict[str, Any]]] = field(default_factory=list)   # per axis, what the page makes of a grouping axis (``_grouping_page``) or None
    table: Optional[Dict[str, Any]] = None        # ``reference.counts.count_table``'s answer, made on first use


def _pool(moments):
    """``(n, sum, sumsq)`` of every cell the grid counts, summed in grid order as the page does."""
    n = s = ss = 0.0
    for row in moments:
        n += float(row[0])
        s += float(row[1])
        ss += float(row[2])
    return n, s, ss


def _check_tier(plan):
    if plan.tier == "refused":
        raise refused("groups_too_expensive", "The grid would take longer than the product allows.", gene_score.confirm_max_s())
    if plan.tier == "confirm":
        raise refused("confirm_needed", "The grid would take long enough that the page asks first.")


def _rows_of(ctx):
    """The cells shown, as the route resolves its subset (None: every cell)."""
    return ctx.rows


def grid_of(ctx, panel):
    """The grid of ``panel`` over the cells shown, computed once.

    Raises:
        Refused: The page sends no request for this configuration (``NoRequest``), or the product refuses it (a limit, a source, its cost).
    """
    cache = ctx.__dict__.setdefault(_STATE, {})
    if panel not in cache:
        cache[panel] = _compute(ctx, panel)
    return cache[panel]


def _compute(ctx, panel):
    config = config_of(ctx, panel)
    known = request_context(ctx, config)
    try:
        body = rq.grid_request(config, known)
    except rq.NoRequest as e:
        raise refused(e.reason or e.state, str(e)) from e
    try:
        parsed = cell_grid.parse_request(body)
        plan = cell_grid.plan(ctx.reader, ctx.path, parsed)
        _check_tier(plan)
        result = None
        for _kind, payload in cell_grid.compute(plan, _rows_of(ctx)):
            result = payload
    except gene_score.ScoreError as e:
        raise refused(e.reason, e.message, e.extra.get("limit")) from e
    if result.refused is not None:
        raise refused(result.refused.get("reason", "refused"), None, result.refused.get("limit"))
    shape = tuple(len(a["levels"]) for a in result.axes)
    inputs = inputs_of(config)
    if len(inputs) != len(result.axes):
        raise refused("failed", f"The grid has {len(result.axes)} axes for the inputs {inputs}.")
    moments = None if result.moments is None else np.asarray(result.moments, dtype=np.float64).reshape(-1, 5)
    pages = [known["pages"].get(rq.source_id(source)) if source else None
             for source in ((_input_of(config, name, i)["partitioning"] or {}).get("source") for i, name in enumerate(inputs))]
    if _is_set_plot(config) and any(p and p["off"] for p in pages):
        raise refused("needs_page", "A set of a grouping with groups turned off: the page marks those sets off.")
    return Grid(panel=panel, config=config, body=body, inputs=inputs, result=result, n_shown=int(result.n_shown), axes=list(result.axes), shape=shape, pages=pages,
                counts=np.asarray(result.counts).reshape(shape), moments=moments, pooled=None if moments is None else _pool(moments),
                table_axes=[{"input": n, "levels": k} for n, k in zip(inputs, shape)])


# ------------------------------------------------------------------------------------------------------------------------ the table the page draws

def _input_of(config, name, i):
    """What ``count_table`` takes of one axis: its input, its set (sets) and the configuration's own choice of its levels."""
    if name == "sets":
        sets = config.get("sets") or []
        order = sets_order(config)
        return {"input": "sets", "set": order[i], "partitioning": sets[order[i]]}
    part = (config.get("value") or {}).get("factor") if name == "factor" else config.get(name)
    return {"input": name, "partitioning": part or {}}


def _is_set_plot(config):
    return bool(rq._MODES[config["mode"]].get("sets"))


def page_axes(g):
    """The reply's axes as the page holds them: a grouping's axis carries the grouping's display order and its groups turned off."""
    return [{**axis, "order": page["order"], "off": page["off"]} if page else axis for axis, page in zip(g.axes, g.pages)]


def _value_kind(config):
    return (config.get("value") or {}).get("kind")


def table_of(g):
    """The table of the page for the grid (``count_table``): the levels it draws, the padding, the cells with no value and the pie's @other taken out.

    The axes carry the page's ``order`` and ``off`` of a grouping (``page_axes``); the ``absent`` levels are page state and are not given.
    """
    from annzarro.agent.plotspec.reference import counts as rc
    if g.table is None:
        config = g.config
        rings = ((config.get("rings") or {}).get("by") == "factors") if isinstance(config.get("rings"), dict) else False
        inputs = [_input_of(config, name, i) for i, name in enumerate(g.inputs)]
        g.table = rc.count_table(config["mode"], inputs, page_axes(g), g.counts.reshape(-1).tolist(), None if g.moments is None else g.moments.reshape(-1).tolist(),
                                 value_kind=_value_kind(config), rings=rings, slice_min=config.get("sliceMin"),
                                 slices_max=config.get("slicesMax"), counted=g.result.n_counted)
    return g.table


def table_axes(table):
    """The axes as the share, height and region functions take them: each input with the number of levels the table draws."""
    return [{"input": a["input"], "levels": d} for a, d in zip(table["axes"], table["dims"])]


def table_pool(table):
    pool = table["pooled"]
    return None if pool is None else (pool["n"], pool["sum"], pool["sumsq"])
