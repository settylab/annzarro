"""Evaluators of the family subset: the rule ``subset.rank`` and the element ``view#subset`` (design-0100-plot-spec.md 11.1).

The subset is resolved as the routes resolve a ``subset`` parameter (``annzarro.core.subset.resolve``: ``parse_spec``, then ``get_subset`` and
``select_indices``), in process, on the specification's effective subset with the site's defaults already written in (``n`` null: every cell). The
function sets ``ctx.rows`` to the sorted dataset rows of the cells shown (None for every cell, which is how the product serves a subset that keeps
them all) so that every later node reads the shown cells only. The reference ``subset_rows`` is the second party of the tests, not used here.
"""
import json

import numpy as np



def _body(step):
    """The subset parameter the page would send for this step: ``n``, ``seed``, ``where``, ``balance`` and, when a part is stepped to, ``part``."""
    body = {"n": step.get("n"), "seed": step.get("seed", 0)}
    if step.get("balance") is not None:
        body["balance"] = step["balance"]
    if step.get("where"):
        body["where"] = step["where"]
    if step.get("part") is not None:
        body["part"] = step["part"]
    return body


def _dataset_order(rows):
    """Rows in dataset order (sorted ascending, int64), as the product's ``Subset.indices``."""
    return np.sort(np.asarray(rows, dtype=np.int64))


def _show(ctx, rows):
    """The cells shown from here on (None: every cell)."""
    ctx.rows = rows


def _n_obs(reader, path):
    from annzarro.agent.plotspec.evaluate import Refused
    shape = (reader.get_metadata(path) or {}).get("shape") or ()
    if not shape:
        raise Refused("unavailable", "the cell count of the dataset is unknown")
    return int(shape[0])


def auto_rows(ctx):
    """The rows of the default subset for this dataset (``auto``: every cell up to the site's threshold, else its size): None for every cell.

    Where the page replaces a subset the dataset cannot apply (data-manager.js ``_resolveSubset``). The site's lines come from ``ctx.site``.
    """
    from annzarro.core import subset as cell_subset
    config = None
    if ctx.site:
        config = {"ui_subset_threshold": ctx.site.get("subset_threshold"), "ui_subset_size": ctx.site.get("subset_size"),
                  "ui_subset_seed": ctx.site.get("subset_seed")}
    try:
        resolved = cell_subset.resolve(ctx.reader, ctx.path, "auto", config, client=None, low=False)
    except cell_subset.SubsetError as e:
        from annzarro.agent.plotspec.evaluate import Refused
        raise Refused(e.reason, e.message) from e
    return None if resolved is None else _dataset_order(resolved.indices)


def subset_rank(ctx, node_id, node, step):
    """The rows of the subset in force: ``{"eligible", "taken", "rows"}`` (the count the filter passes, the cells shown, their dataset rows)."""
    from annzarro.agent.plotspec.evaluate import Refused
    from annzarro.core import subset as cell_subset
    reader, path = ctx.reader, ctx.path
    try:
        resolved = cell_subset.resolve(reader, path, json.dumps(_body(step)), None, client=None, low=False)
    except cell_subset.SubsetError as e:
        raise Refused(e.reason, e.message) from e
    if resolved is None:                                    # every cell: the product serves it without a subset
        n_obs = _n_obs(reader, path)
        _show(ctx, None)
        return {"eligible": n_obs, "taken": n_obs, "rows": np.arange(n_obs, dtype=np.int64)}
    rows = _dataset_order(resolved.indices)
    _show(ctx, rows)
    return {"eligible": int(resolved.info["n_eligible"]), "taken": int(len(rows)), "rows": rows}


EVALUATORS = {"subset.rank": subset_rank}
