"""Adapters of the family ``bins``: the rules ``bin.<method>@1`` and ``subset.rank@1``.

A ``bin.*`` node (aspect ``factor:*``) holds, before the step, the raw column of its source over the node's rows: an
ndarray of numbers (read as float64; a value that is not finite has no value). The step returns the factor of the shared
format: ``{"codes": int64 ndarray (-1 = no level), "levels": [level labels in order], "edges": [float, ...]}``. The codes
are the reference's ``bin_index`` levels (the zero bin, when asked, is level 0 and the bins follow) with the reference's
"no level" (65535) written as -1. The labels are this module's own text (the page's wording is not modelled): ``@zero``,
then ``[low, high)`` for each bin (the last one closed), ``< t`` / ``[t, u)`` / ``>= t`` for manual thresholds, the
value itself for each category, ``all`` for a degenerate column. ``edges`` are the reference's edges as a list. A value
that is already a factor (a dict) or None gives None.

A ``subset.rank`` node is the view's own ``view#subset``: its value is ``numpy.arange(n_obs)`` (the rows of the dataset)
and the step is the subset dict (``n``, ``seed``, ``where``, ``balance``, ``part``). It returns the int64 row positions.
A non-empty ``where`` is computed only when an input of aspect ``filter`` gives the rows that pass it (the mask is made
from them); a ``balance`` only when an input of aspect ``column`` or ``factor`` gives the balance column (raw, one value
for each dataset row). Without them the result is None.
"""
import numpy as np

NEEDS = {
    "bin.equal_width@1": (),
    "bin.equal_count@1": (),
    "bin.log@1": (),
    "bin.manual@1": (),
    "bin.categories@1": (),
    "subset.rank@1": (),
}

#: The reference's "no level" (``NO_LEVEL`` of the reference module, which is not a function and so not in ``ctx["refs"]``).
_NO_LEVEL = 0xFFFF
#: Step keys that make the recipe, by the recipe's field name (the method is the rule's, its base id).
_RECIPE_KEYS = ("bins", "thresholds", "zero_bin", "range", "outside", "edges_from", "edges_within")


def _num(v):
    """A number as text: whole numbers without a point."""
    v = float(v)
    return str(int(v)) if v.is_integer() else repr(v)


def _labels(method, edges, degenerate, zero_bin):
    """The level labels, in the order of the codes."""
    edges = [float(e) for e in edges]
    if degenerate:
        names = ["all"] if not edges else [_num(edges[0])]
    elif method == "manual":
        names = ["< " + _num(edges[0])] + [f"[{_num(a)}, {_num(b)})" for a, b in zip(edges[:-1], edges[1:])] + [">= " + _num(edges[-1])]
    elif method == "categories":
        names = [_num(e) for e in edges]
    else:
        last = len(edges) - 2
        names = [f"[{_num(a)}, {_num(b)}" + ("]" if i == last else ")") for i, (a, b) in enumerate(zip(edges[:-1], edges[1:]))]
    return (["@zero"] if zero_bin else []) + names


def _bin(function, value, step, inputs, ctx):
    if value is None or isinstance(value, dict):
        return None
    method = step["rule"].split("@")[0].split(".")[1]
    recipe = {"method": method}
    for key in _RECIPE_KEYS:
        if step.get(key) is not None:
            recipe[key] = step[key]
    values = np.asarray(value)
    found = function(values, recipe)
    levels, _ = ctx["refs"]["bin_index"](values, found, recipe)
    levels = np.asarray(levels).reshape(-1)
    codes = np.where(levels == _NO_LEVEL, -1, levels.astype(np.int64))
    edges = np.asarray(found["edges"], dtype=np.float64)
    names = _labels(method, edges.tolist(), bool(found["degenerate"]), bool(recipe.get("zero_bin", False)) and method != "categories")
    return {"codes": codes, "levels": names, "edges": edges.tolist(), "missing": _no_value(values, method, bool(recipe.get("zero_bin", False)))}


def _no_value(values, method, zero_bin):
    """Which cells have no value as the product's grid counts them (its level ``@na``): NaN, and under log bins without the zero bin a value
    at or below 0. An infinity, a value outside the edges and a category nobody listed are left out of every level instead."""
    v = np.asarray(values, dtype=np.float64)
    missing = np.isnan(v)
    if method == "log" and not zero_bin:
        missing |= np.isfinite(v) & (v <= 0)
    return missing


def _input_of(ctx, inputs, aspects):
    """The first input whose aspect (the part before ':') is one of ``aspects``, or None."""
    for i, aspect in enumerate(ctx["aspects"]):
        if str(aspect).split(":")[0] in aspects and i < len(inputs):
            return inputs[i]
    return None


def _subset(function, value, step, inputs, ctx):
    if value is None:
        return None
    n_obs = int(np.asarray(value).size)
    eligible = None
    if step.get("where"):
        passing = _input_of(ctx, inputs, ("filter",))
        if passing is None:
            return None
        eligible = np.zeros(n_obs, dtype=bool)
        eligible[np.asarray(passing, dtype=np.int64)] = True
    balance = None
    if step.get("balance") is not None:
        balance = _input_of(ctx, inputs, ("column", "factor"))
        if balance is None or isinstance(balance, dict):
            return None
    part = step.get("part")
    return function(n_obs, step.get("n"), step.get("seed", 0) if step.get("seed") is not None else 0, eligible,
                    part=0 if part is None else part, balance=balance)


ADAPTERS = {
    "bin.equal_width@1": _bin,
    "bin.equal_count@1": _bin,
    "bin.log@1": _bin,
    "bin.manual@1": _bin,
    "bin.categories@1": _bin,
    "subset.rank@1": _subset,
}
