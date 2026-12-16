"""Adapters of the grid and of the grouping: ``count.count@1``, ``grid.counts@1`` and ``groups.build@1``.

A factor (input aspect ``factor:*``) is the raw column of a category, boolean or text source, or ``{"codes", "levels"}`` as a ``bin.*`` step returns
it. Levels are the product's LEVEL IDS (``c:<value>``, ``bin:<i>``, ``@zero``, ``@na``), which a stored ``visible`` names. A column tagged with
``categories`` has a level per category in that order, an empty one kept; a boolean ``c:false``, ``c:true``; text its values in code point order;
None, NaN and "" are missing. A number no ``bin.*`` step cut gives None (the product's default binning is not modelled). A dict with ``shown`` has
no level for an off group. Only ``factor`` inputs are read, in order, on the node's rows. ``_factor``: ``with_na`` puts a cell with no value in
``@na``, last, when any is (a cell a bin rule left out by ``outside`` stays -1); ``grouping``: every cell with no level has no value.

``grid.counts``, ``count.count``: ``counts`` over the factors as axes (``cell_grid``); ``mode`` is the page's or the grid's name, ``sets`` is None;
``unticked``, ``ticked``, ``fixed``, ``levels`` and ``rest`` are the factor nodes'.

``groups.build`` on a ``groups`` node: ``group_cells`` of the factors (labels as text), with ``separator``, ``small``, ``visible``. On a ``factor:*``
node (a source, no factor input) the value is the factor, ``{"codes", "levels"}``: the default ``rest`` puts a cell with no value in ``@na`` (last),
``exclude`` in none; a factor node with its own ``groups.build`` step has decided that, any other has the default. ``unticked``, ``ticked``,
``levels`` or a ``bin.*`` step with ``outside: exclude`` (refused by the product) give None. A float category is written as the product writes a
number except under 1e-4 in size (Python's ``repr``, not ECMAScript's, differs there; chosen).

A stop (``OffByOverride``, ``NoGroupShown``; the node says "not computed" with the name): an entry of ``groupOverrides`` with ``off: true`` and a
key, in the ``look`` of a node of the grouping's panel (the page moves it into ``visible``; the specification keeps the entry), and a ``visible`` of
mode ``only`` with no key (the page turns every group off).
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


def _level_id(v):
    v = _plain(v)
    if v is None or v != v:
        return "@na"
    if isinstance(v, bool):
        return "c:" + str(v).lower()
    if isinstance(v, float):
        return "c:" + (str(int(v)) if v == int(v) and abs(v) < 1e21 else repr(v) if abs(v) != float("inf") else "Infinity" if v > 0 else "-Infinity")
    return "c:" + str(v)


def _factorize(column):
    a = np.asarray(column)
    cats = getattr(column, "categories", None)
    if cats is not None:
        ids = [_level_id(c) for c in cats]
        if len(set(ids)) != len(ids):
            return None
        index = {_plain(c): i for i, c in reversed(list(enumerate(cats)))}
        codes = np.array([index.get(_plain(v), -1) for v in a.ravel().tolist()], dtype=np.int64).reshape(a.shape)
        return codes, ids, codes < 0
    gone = _missing(a)
    present = [_plain(v) for v in a[~gone].ravel().tolist()]
    codes = np.full(a.shape, -1, dtype=np.int64)
    if a.dtype.kind == "b":
        codes[~gone] = [int(v) for v in present]
        return codes, ["c:false", "c:true"], gone
    if a.dtype.kind not in "USO" or not all(isinstance(v, str) for v in present):
        return None
    levels, inverse = np.unique(np.asarray(present, dtype=str), return_inverse=True)
    codes[~gone] = np.asarray(inverse).reshape(-1)
    return codes, ["c:" + str(v) for v in levels.tolist()], gone


def _factor(value, text=False, with_na=False, grouping=False):
    if value is None:
        return None
    if isinstance(value, dict):
        if value.get("codes") is None or value.get("levels") is None:
            return None
        codes, levels = np.asarray(value["codes"], dtype=np.int64), [_plain(v) for v in value["levels"]]
        gone = codes < 0 if grouping else np.asarray(value["missing"] if value.get("missing") is not None else np.zeros(codes.shape), dtype=bool)
        shown = value.get("shown")
        if shown is not None and len(shown) == len(levels) and not all(shown):
            codes = np.append(np.where(shown, np.cumsum(shown) - 1, -1), -1)[codes]
            levels = [v for v, on in zip(levels, shown) if on]
    else:
        made = _factorize(value)
        if made is None:
            return None
        codes, levels, gone = made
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


def _steps_of_input(ctx, i):
    names = (ctx.get("node") or {}).get("inputs") or []
    nodes = (ctx.get("spec") or {}).get("nodes") or {}
    return ((nodes.get(names[i]) or {}).get("steps") or []) if i < len(names) else []


def _kinds(steps):
    rules = [str(s.get("rule")) for s in steps]
    return any(r.startswith("groups.build") for r in rules), not any(r.startswith("bin.") and s.get("outside") == "exclude" for r, s in zip(rules, steps))


OffByOverride, NoGroupShown = (type(name, (Exception,), {}) for name in ("OffByOverride", "NoGroupShown"))


def _stop_on_old_forms(step, ctx):
    visible = step.get("visible")
    if isinstance(visible, dict) and visible.get("mode") == "only" and not visible.get("keys"):
        raise NoGroupShown("only, and no group named")
    panel = (ctx.get("node") or {}).get("panel")
    for node in ((ctx.get("spec") or {}).get("nodes") or {}).values():
        if panel is not None and node.get("panel") == panel and any(
                isinstance(e, dict) and e.get("off") is True and e.get("key") for e in (node.get("look") or {}).get("groupOverrides") or []):
            raise OffByOverride("a group switched off in an older link")


def groups_build(function, value, step, inputs, ctx):
    _stop_on_old_forms(step, ctx)
    picked = [i for i in range(len(inputs)) if _aspect(ctx, i) == "factor"]
    if not picked:
        if value is None or any(step.get(k) for k in ("unticked", "ticked", "levels")) or not _kinds((ctx.get("node") or {}).get("steps") or [])[1]:
            return None
        made = _factor(value, with_na=step.get("rest") != "exclude", grouping=True)
        if made is None:
            return None
        out = {"codes": made[0], "levels": made[1]}
        if isinstance(value, dict) and value.get("edges") is not None:
            out["edges"] = value["edges"]
        return out
    codes, levels = [], []
    for i in picked:
        resolved, clamps = _kinds(_steps_of_input(ctx, i))
        made = _factor(inputs[i], True, with_na=not resolved, grouping=True) if clamps else None
        if made is None:
            return None
        codes.append(made[0])
        levels.append(made[1])
    return function(codes, levels, **{k: step[k] for k in ("separator", "small", "visible") if step.get(k) is not None})


ADAPTERS = {
    "count.count@1": grid_counts,
    "grid.counts@1": grid_counts,
    "groups.build@1": groups_build,
}
