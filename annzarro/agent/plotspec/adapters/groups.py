"""Adapters of the grid and of the grouping: ``count.count@1``, ``grid.counts@1`` and ``groups.build@1``.

A factor (the input aspect ``factor:*``) is read in either form of the shared format: the raw column (an array of
numbers or text), which this module factorizes (levels are the distinct non-missing values in sorted order, numbers
numerically and text by code point; codes are the positions; ``None``, NaN and the empty text are missing, code -1), or
``{"codes": int64 array, -1 missing, "levels": [labels]}`` as a ``bin.*`` step returns it (an ``"edges"`` key is not read).
Only inputs whose aspect is ``factor`` are read, in the order of the node's inputs: the first is the first axis (the slowest of
the grid, the first of a group's key). The values are already the cells of the node's rows (the factor nodes carry the rows),
so no mask is passed to the reference: a ``rows``, ``subset`` or ``mask`` input is not read, and a factor that is shorter or
longer than the others is the reference's own error. An input that is None, or a factor with no codes, gives None.

``grid.counts`` and ``count.count``: the node ``counts`` takes the factors as axes and returns exactly what ``cell_grid``
returns (``counts``, ``shape``, ``cells_counted``, ``cells_shown``), which the families that read counts consume. The
step's ``mode`` is the page's (``bar``, ``pie``, ``heatmap``, ``histogram``, ``density``, ``hist2d``, ``density2d``) or the
grid's own name (``categorical``, ``1d``, ``2d``, ``sets``); the page's name is turned into the grid's with the table the
page uses (``wire``). The mode only says how many axes are allowed, so a count with a wrong number of axes raises the
reference's error; a step with no mode (``count.count`` has none) takes the reference's default. The step's ``unticked``,
``ticked``, ``fixed``, ``levels`` and ``rest`` are not read: the grid does not make levels, the factor nodes do. A ``sets``
mode needs set inputs, not factors, which this module does not read: such a node is None.

``groups.build``: on a node of aspect ``groups`` (inputs ``factor:*``, no source) the value is exactly what ``group_cells``
returns (``groups``, ``keys``, ``sizes``, ``cells_grouped``, ``codes`` int32 with -1 in no group, ``shown``, ``n_small``,
``n_small_cells``); the labels of the factors are turned into text for the names (the names join them with ``separator``).
The step's ``separator``, ``small`` and ``visible`` are passed on. Its ``partitionings`` is not read (the factor inputs are
the partitionings), nor are ``unticked``, ``ticked``, ``fixed``, ``levels`` and ``rest`` on this node: they are None here, the
factor nodes carry them.

The same rule can follow the bin step of a ``factor:*`` node (a source and no factor input): the value is then the factor
itself, ``{"codes", "levels"}`` (an ``edges`` key of the value is kept), made from the raw column when it has no bin step.
The reference starts from codes and does NOT take ``unticked``, ``ticked``, ``levels`` (the levels the user listed), nor
``fixed`` and ``rest`` (what becomes of the cells that are not listed): a step that sets ``unticked``, ``ticked`` or
``levels`` therefore gives None, because the factor would carry a level list the product does not have. A step with only
``fixed`` or ``rest`` leaves the factor as it is: with no level listed, there is no cell for ``rest`` to move (``exclude``
is what the bin step's codes already say, -1).
"""
import numpy as np

#: The grid's mode of each mode of the page (``MODES[...].wire`` of the count-plot model); the grid's own names stand for themselves.
_WIRE = {"bar": "categorical", "pie": "categorical", "heatmap": "categorical", "histogram": "1d", "density": "1d",
         "hist2d": "2d", "density2d": "2d", "venn": "sets", "upset": "sets",
         "categorical": "categorical", "1d": "1d", "2d": "2d", "sets": "sets"}

NEEDS = {
    "count.count@1": ("factor",),
    "grid.counts@1": ("factor",),
    "groups.build@1": (),
}


def _plain(v):
    """A label as a plain Python value (bytes decoded, numpy scalars unwrapped)."""
    if isinstance(v, bytes):
        return v.decode("utf-8", "replace")
    return v.item() if isinstance(v, np.generic) else v


def _missing(a):
    """Which cells of the raw column are missing: None, NaN, the empty text."""
    kind = a.dtype.kind
    if kind in "fc":
        return np.isnan(a)
    if kind == "O":
        return np.array([v is None or (isinstance(v, str) and v == "") or (isinstance(v, float) and v != v) for v in a.tolist()], dtype=bool)
    if kind in "US":
        return a == ("" if kind == "U" else b"")
    return np.zeros(a.shape, dtype=bool)


def _factorize(column):
    """``(codes, levels, missing)`` of a raw column: sorted distinct non-missing values, positions, -1 where missing."""
    a = np.asarray(column)
    gone = _missing(a)
    levels, inverse = np.unique(a[~gone], return_inverse=True)
    codes = np.full(a.shape, -1, dtype=np.int64)
    codes[~gone] = np.asarray(inverse).reshape(-1)
    return codes, [_plain(v) for v in levels.tolist()], gone


def _factor(value, text=False, with_na=False):
    """``(codes, levels)`` of a factor value in either form, or None; ``text`` turns the labels into text.

    ``with_na``: a cell with no value (``missing`` of a ``bin.*`` factor, or a missing value of a raw column) is in the level ``@na``,
    placed last, when any cell is (the grid counts it; a cell that a bin rule left out, ``outside``, stays -1)."""
    if value is None:
        return None
    if isinstance(value, dict):
        if value.get("codes") is None or value.get("levels") is None:
            return None
        codes, levels = np.asarray(value["codes"], dtype=np.int64), [_plain(v) for v in value["levels"]]
        gone = np.asarray(value["missing"], dtype=bool) if value.get("missing") is not None else np.zeros(codes.shape, dtype=bool)
    else:
        codes, levels, gone = _factorize(value)
    if with_na and gone.any():
        codes, levels = np.where(gone, len(levels), codes), levels + ["@na"]
    return codes, ([str(v) for v in levels] if text else levels)


def _aspect(ctx, i):
    aspects = ctx.get("aspects") or []
    return str(aspects[i]).split(":")[0] if i < len(aspects) else ""


def _axes(inputs, ctx, text=False, with_na=False):
    """``(codes list, levels list)`` of the ``factor`` inputs in order, or None when there is none or one is not computed."""
    picked = [i for i in range(len(inputs)) if _aspect(ctx, i) == "factor"]
    if not picked:
        return None
    made = [_factor(inputs[i], text, with_na) for i in picked]
    if any(m is None for m in made):
        return None
    return [m[0] for m in made], [m[1] for m in made]


def grid_counts(function, value, step, inputs, ctx):
    axes = _axes(inputs, ctx, with_na=True)
    if axes is None:
        return None
    mode = step.get("mode")
    kwargs = {} if mode is None else {"mode": _WIRE.get(mode, mode)}
    if kwargs.get("mode") == "sets":
        return None
    return function(axes[0], axes[1], **kwargs)


def groups_build(function, value, step, inputs, ctx):
    axes = _axes(inputs, ctx, text=True)
    if axes is None:
        if value is None or any(step.get(k) for k in ("unticked", "ticked", "levels")):
            return None
        made = _factor(value)
        if made is None:
            return None
        out = {"codes": made[0], "levels": made[1]}
        if isinstance(value, dict) and value.get("edges") is not None:
            out["edges"] = value["edges"]
        return out
    kwargs = {}
    if step.get("separator") is not None:
        kwargs["separator"] = step["separator"]
    if step.get("small") is not None:
        kwargs["small"] = step["small"]
    if step.get("visible") is not None:
        kwargs["visible"] = step["visible"]
    return function(axes[0], axes[1], **kwargs)


ADAPTERS = {
    "count.count@1": grid_counts,
    "grid.counts@1": grid_counts,
    "groups.build@1": groups_build,
}
