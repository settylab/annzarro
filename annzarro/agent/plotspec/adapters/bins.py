"""Adapters of the family ``bins``: the rules ``bin.<method>@1`` and ``subset.rank@1``.

A ``bin.*`` node (aspect ``factor:*``) holds the raw column of its source (read as float64; a value that is not finite has no value). The step
returns ``{"codes": int64 (-1 = no level), "levels", "edges", "missing"}``: the codes are the reference's ``bin_index`` levels (the zero bin is
level 0) with 65535 written -1; the levels are the product's LEVEL IDS (``@zero``, ``bin:<i>`` with ``bin:0`` for a degenerate column, ``c:<value>``
for a number split by its values: a whole number as an integer, else the text the page writes for a number). ``missing`` is the cells the grid counts in ``@na``. A dict or None input gives None. When the recipe takes its edges from every cell (``edges_from: all``, a grouping's default) and the node works on some rows only, the edges are found over the column of every cell of the dataset (ctx ``read_source``), the levels assigned to the rows; a column that cannot be read so is the stop ``EdgesNeedEveryCell``. A subset ``part`` the product refuses (not a whole number, below 0) is the stop ``PartRefused``. ``edges_within: kept`` is the stop ``EdgesWithinKept`` where the
edges would be cut over the cells some factor above leaves out (the node does not know them), and on a Count axis (the product refuses it). A refusal of the reference's own
(a ``ValueError`` that starts ``<reason>:``) is a stop named by its reason (``TooManyLevels``, ``BadBins``, ``RangeTooWide`` ...). The zero bin is a level only when a cell is in it.

A ``subset.rank`` node is the view's own ``view#subset``: its value is ``numpy.arange(n_obs)`` (the rows of the dataset)
and the step is the subset dict (``n``, ``seed``, ``where``, ``balance``, ``part``). It returns the int64 row positions.
A non-empty ``where`` is computed only when an input of aspect ``filter`` gives the rows that pass it (the mask is made
from them); a ``balance`` only when an input of aspect ``column`` or ``factor`` gives the balance column (raw, one value
for each dataset row). Without them the result is None.
A stored ``view.subset`` is read as the page (static/js/utils/subset.js ``canonicalSubset``, ``normalizeViewSubset``) and the server (core/subset.py
``_int``) read it, or stopped as ``SubsetValueDropped`` before any reference call. The page drops a stored subset whole and opens the site's default
subset when ``n`` is neither null nor a whole number of at least 1, ``seed`` is no whole number in [0, 2**32 - 1] (a null seed too: only an absent
one means 0), or ``balance`` has no ``n``. The server refuses an ``n`` above 2**62 and a ``balance`` that is no non-empty text, and a ``part``
above 0 needs an ``n``. A whole float counts as the integer (``Number.isInteger``); a string, a bool, a fractional or non-finite float and a marker
string do not. A ``subset_value_dropped`` finding of the build stops as well.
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

EdgesNeedEveryCell, PartRefused, EdgesWithinKept, SubsetValueDropped = (
    type(name, (Exception,), {}) for name in ("EdgesNeedEveryCell", "PartRefused", "EdgesWithinKept", "SubsetValueDropped"))

#: The reference's "no level" (``NO_LEVEL`` of the reference module, which is not a function and so not in ``ctx["refs"]``).
_NO_LEVEL = 0xFFFF
#: Step keys that make the recipe, by the recipe's field name (the method is the rule's, its base id).
_RECIPE_KEYS = ("bins", "thresholds", "zero_bin", "range", "outside", "edges_from", "edges_within")


def _number_text(value, text):
    """``Number.prototype.toString`` of the value, given its shortest round-trip digits ``text`` (the page writes a number so)."""
    if value == 0:
        return "0"
    mant, _, exp = text.lstrip("-").partition("e")
    whole, _, frac = mant.partition(".")
    digits = whole + frac
    n = len(whole) + (int(exp) if exp else 0)
    n -= len(digits) - len(digits.lstrip("0"))
    s = digits.strip("0") or "0"
    k = len(s)
    sign = "-" if value < 0 else ""
    if k <= n <= 21:
        return sign + s + "0" * (n - k)
    if 0 < n <= 21:
        return sign + s[:n] + "." + s[n:]
    if -6 < n <= 0:
        return sign + "0." + "0" * (-n) + s
    e = n - 1
    return sign + s[0] + ("." + s[1:] if k > 1 else "") + ("e+" if e >= 0 else "e-") + str(abs(e))


def _labels(method, edges, degenerate, zero_bin, dtype):
    if method == "categories":
        return ["c:" + _number_text(float(v), str(np.float32(v)) if dtype == np.float32 else repr(float(v))) for v in edges]
    count = 1 if degenerate else len(edges) + 1 if method == "manual" else len(edges) - 1
    return (["@zero"] if zero_bin else []) + [f"bin:{i}" for i in range(count)]


def _bin(function, value, step, inputs, ctx):
    if value is None or isinstance(value, dict):
        return None
    method = step["rule"].split("@")[0].split(".")[1]
    recipe = {"method": method}
    for key in _RECIPE_KEYS:
        if step.get(key) is not None:
            recipe[key] = step[key]
    if method == "categories" and "edges_from" not in recipe:        # the builder keeps it aside for this method (its rule has no such setting); the page and the product take it
        for key, entry in ((ctx.get("node") or {}).get("not_applied") or {}).items():
            if key.endswith("binning.edges_from") and isinstance(entry, dict) and entry.get("value") in ("all", "shown"):
                recipe["edges_from"] = entry["value"]
    values = np.asarray(value)
    if recipe.get("edges_within") == "kept":
        _check_within_kept(ctx)
    try:
        found = function(_edge_values(values, recipe, ctx), recipe, max_bins=_max_bins(ctx))
        levels, _ = ctx["refs"]["bin_index"](values, found, recipe, max_bins=_max_bins(ctx))
    except ValueError as error:
        raise _named(error) from None
    levels = np.asarray(levels).reshape(-1)
    codes = np.where(levels == _NO_LEVEL, -1, levels.astype(np.int64))
    edges = np.asarray(found["edges"], dtype=np.float64)
    zero = bool(recipe.get("zero_bin", False)) and method != "categories"
    names = _labels(method, edges.tolist(), bool(found["degenerate"]), zero, values.dtype)
    if zero and not (codes == 0).any():                      # the axis lists @zero only when a cell is in it (cell_grid.py)
        names, codes = names[1:], np.where(codes > 0, codes - 1, codes)
    return {"codes": codes, "levels": names, "edges": edges.tolist(), "missing": _no_value(values, method, bool(recipe.get("zero_bin", False)), recipe.get("outside"))}


def _max_bins(ctx):
    """The most bins this node's consumer takes."""
    nodes = (ctx.get("spec") or {}).get("nodes") or {}
    me = ctx.get("node_id")
    consumers = [n for n in nodes.values() if me in (n.get("inputs") or [])]
    given = ctx.get("limits") or {}

    def limit(name, default):
        v = given.get(name)
        v = int(v) if isinstance(v, float) and v.is_integer() else v
        return v if isinstance(v, int) and not isinstance(v, bool) and v > 0 else default
    groups = limit("groups", 2000)          # every axis and grouping is held to it as well
    if not consumers or any(any(str(s.get("rule", "")).startswith("groups.build") for s in n.get("steps") or []) for n in consumers):
        return min(1000, groups)            # a node with a grouping consumer (with or without a Count axis too) takes the smaller, the grouping's
    return min(groups, max(limit("grid_2d_bins", 512), limit("grid_1d_bins", 2000), limit("grid_categorical_levels", 200)))


def _named(error):
    """A reference refusal ``<reason>: <message>`` as a stop named by its reason; any other error as it is."""
    reason = str(error).split(":", 1)[0]
    if reason and reason.replace("_", "").isalpha() and reason.islower():
        return type("".join(w.title() for w in reason.split("_")), (ValueError,), {})(str(error))
    return error


def _check_within_kept(ctx):
    """``edges_within: kept`` cuts the edges over the cells the factors above leave in a group, which this node does not know: a stop where
    a factor above can leave cells out (``rest: exclude``), and on a Count axis, where the product refuses it (no factors above)."""
    nodes = (ctx.get("spec") or {}).get("nodes") or {}
    me = ctx.get("node_id")
    for node in nodes.values():
        names = node.get("inputs") or []
        if me not in names:
            continue
        if not any(str(s.get("rule", "")).startswith("groups.build") for s in node.get("steps") or []):
            raise EdgesWithinKept("a Count axis has no factors above it: the product refuses edges_within kept")
        for above in names[:names.index(me)]:
            if any(str(s.get("rule", "")).startswith("groups.build") and s.get("rest") == "exclude" for s in (nodes.get(above) or {}).get("steps") or []):
                raise EdgesWithinKept("the edges would be cut over the cells the factors above keep: not computed here")


def _edge_values(values, recipe, ctx):
    """The values the edges are found from: the node's own, or, when the edges come from every cell (a grouping's default) and the node
    works on some rows only, the source's values over every cell of the dataset."""
    if recipe.get("edges_from") != "all" or ctx.get("rows") is None:
        return values
    source = (ctx.get("node") or {}).get("source")
    read = ctx.get("read_source")
    if read is None or not isinstance(source, dict) or source.get("slot") not in ("obs", "obsm", "X", "layer") or source.get("axis") == "var":
        raise EdgesNeedEveryCell("the edges come from every cell and the column is not readable over every cell here")
    every = np.asarray(read(source))
    if every.ndim != 1 or every.size < values.size:
        raise EdgesNeedEveryCell("the column over every cell has another shape")
    return every


def _no_value(values, method, zero_bin, outside=None):
    """Which cells have no value as the grid counts them (its level ``@na``): NaN; under outside clamp an infinity too (it is moved to
    the first or last bin only when finite); under log bins without the zero bin a value at or below 0."""
    v = np.asarray(values, dtype=np.float64)
    missing = np.isnan(v)
    if outside != "exclude":
        missing |= np.isinf(v)
    elif method == "log":
        missing |= v == -np.inf
    if method == "log" and not zero_bin:
        missing |= np.isfinite(v) & (v <= 0)
    return missing


def _input_of(ctx, inputs, aspects):
    """The first input whose aspect (the part before ':') is one of ``aspects``, or None."""
    for i, aspect in enumerate(ctx["aspects"]):
        if str(aspect).split(":")[0] in aspects and i < len(inputs):
            return inputs[i]
    return None


def _whole(value, low, high):
    """``value`` as an int when it is a non-bool whole number in [low, high] (a whole float too), else None."""
    if isinstance(value, bool):
        return None
    if isinstance(value, float):
        if not value.is_integer():
            return None
        value = int(value)
    if not isinstance(value, int) or not low <= value <= high:
        return None
    return value


def _js_truthy(value):
    """JS truthiness of a stored balance (``if (spec.balance)``): None, false, 0, -0.0 and "" are falsy; a list and {} are truthy (unlike Python for {})."""
    if value is None or value is False or value == "":
        return False
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return value != 0 and value == value
    return True


def _js_text_is_empty(value):
    """Whether JS ``String(value)`` is "" for a stored list or text: ``String([])``, ``String([""])``, ``String([null])`` and ``String([[]])`` are, and a
    list of two (even two nulls) is ",". A number, a bool and an object are never empty text."""
    if isinstance(value, list):
        return len(value) == 0 or (len(value) == 1 and (value[0] is None or _js_text_is_empty(value[0])))
    return value == ""


def balance_in_effect(value):
    """What the page's two passes leave of a stored balance: the first keeps a truthy one as ``String(balance)``, the second (``if (spec.balance)``)
    drops that text when it is empty. So ``[]``, ``[""]``, ``[null]``, ``[[]]`` with a number of cells are no balance."""
    return _js_truthy(value) and not _js_text_is_empty(value)


def balance_ignored(value, n):
    """Whether the page shows the subset as if it held no balance. A truthy one without a number of cells makes it drop the subset, ``[]`` too."""
    return not _js_truthy(value) if n is None else not balance_in_effect(value)


def _checked_subset(step, ctx):
    """The ``(n, seed)`` the page and the server both take, or the stop ``SubsetValueDropped`` (see the module's text)."""
    findings = ((ctx.get("spec") or {}).get("findings")) or []
    if any(isinstance(f, dict) and f.get("code") == "subset_value_dropped" for f in findings):
        raise SubsetValueDropped("the page drops a subset whose n or seed is no whole number and opens the site's default subset")
    raw_n, raw_seed = step.get("n"), step.get("seed", 0)
    n = None if raw_n is None else _whole(raw_n, 1, 2 ** 62)
    if n is not None and float(n) >= 2 ** 62:                # JSON.parse holds it as the double 2**62, which the page writes as 4611686018427388000
        n = None
    seed = _whole(raw_seed, 0, 2 ** 32 - 1)
    if (raw_n is not None and n is None) or seed is None:
        raise SubsetValueDropped("the page drops a subset whose n or seed is out of range or no whole number")
    balance, part = step.get("balance"), step.get("part")
    if n is None and _js_truthy(balance):                      # a list is truthy in the page's first pass: with no n it throws, and the page drops the subset
        raise SubsetValueDropped("the page drops a subset that balances without a number of cells")
    if balance_in_effect(balance) and not isinstance(balance, str):   # the page sends String(balance), a column the document did not name
        raise SubsetValueDropped("the page drops a subset balance that is no column name (it sends its text, which names no column of the document)")
    if n is None and part is not None and not isinstance(part, bool) and isinstance(part, (int, float)) and part > 0:
        raise PartRefused("the server refuses a subset part without a number of cells")
    return n, seed


def _subset(function, value, step, inputs, ctx):
    if value is None:
        return None
    n, seed = _checked_subset(step, ctx)
    n_obs = int(np.asarray(value).size)
    eligible = None
    if isinstance(step.get("where"), list) and step["where"]:      # the page reads a where that is no list as none
        passing = _input_of(ctx, inputs, ("filter",))
        if passing is None:
            return None
        eligible = np.zeros(n_obs, dtype=bool)
        eligible[np.asarray(passing, dtype=np.int64)] = True
    balance = None
    if balance_in_effect(step.get("balance")):
        balance = _input_of(ctx, inputs, ("column", "factor"))
        if balance is None or isinstance(balance, dict):
            return None
    part = step.get("part")
    if part is not None:
        if isinstance(part, bool) or not isinstance(part, (int, float)) or (isinstance(part, float) and not part.is_integer()) or not 0 <= part < 2 ** 62 or float(part) >= 2 ** 62:
            raise PartRefused("the subset part must be a whole number from 0")
        part = int(part)
    try:
        return function(n_obs, n, seed, eligible, part=0 if part is None else part, balance=balance)
    except ValueError as error:
        if str(error).startswith("part "):
            raise PartRefused("the subset part does not exist for this many cells: " + str(error)) from None
        raise


ADAPTERS = {
    "bin.equal_width@1": _bin,
    "bin.equal_count@1": _bin,
    "bin.log@1": _bin,
    "bin.manual@1": _bin,
    "bin.categories@1": _bin,
    "subset.rank@1": _subset,
}
