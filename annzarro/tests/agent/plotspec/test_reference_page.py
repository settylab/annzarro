"""The reference functions of the page's colour and drawing rules (``annzarro/agent/plotspec/reference/page.py``), held to the page.

The witness is the page's own code: ``tests/js/reference-page-vectors.test.mjs`` runs ``logColorValues``, ``createFilterMask`` (the points
drawn and the colour range, after ``restoreColorRange``), ``colorSortKey`` and ``colorSortOrder``,
``colourBars`` (``colourRange``) and ``processCategories`` and writes what they return to ``tests/data/reference_page_vectors.json``. Each test
here reads the vectors and holds a function equal to them (design 11.5): a number the page holds as float32 is identical after rounding
both sides to float32 (and, since the arithmetic is the same, within 1e-9 relative as float64: chosen), counts, masks, orders and level
lists are identical.

Each function has one named mutation (``MUTATIONS``) that must make its equality check fail, a no-op mutation that must change nothing, and
a test that no function is left without one.
"""
import ast
import json
import math
import re
from pathlib import Path

import numpy as np
import pytest

from annzarro.agent.plotspec.reference import REFERENCES, page

DATA = Path(__file__).resolve().parents[2] / "data"
PAGE_PY = Path(page.__file__)
SENTINELS = {"__nan__": math.nan, "__inf__": math.inf, "__-inf__": -math.inf}
#: float64 comparisons (chosen): the arithmetic is the page's own, so this is slack for libm's log10 and pow only
RTOL = 1e-9


def decode(value):
    """The vector file's text for NaN and the infinities, as numbers."""
    if isinstance(value, str):
        return SENTINELS.get(value, value)
    if isinstance(value, list):
        return [decode(v) for v in value]
    if isinstance(value, dict):
        return {k: decode(v) for k, v in value.items()}
    return value


VECTORS = decode(json.loads((DATA / "reference_page_vectors.json").read_text()))

EXPECTED_RULES = {
    "color.log10": (2, "log_color_values"),
    "color.domain": (2, "color_domain"),
    "points.drop": (2, "drawn_points"),
    "draw.order": (1, "draw_order"),
    "cellgene.range": (1, "color_range"),
    "colour.categorical": (1, "categorical_colours"),
}
FUNCTIONS = ("log_color_values", "color_domain", "drawn_points", "draw_order", "color_range", "categorical_colours")


def f32(values):
    return np.asarray([math.nan if v is None else v for v in np.atleast_1d(values)], dtype=np.float64).astype(np.float32)


def same_number(actual, expected):
    """None when ``actual`` is ``expected`` as the specification holds it: identical after rounding both to float32, and within RTOL as float64."""
    a, e = f32(actual), f32(expected)
    if not np.array_equal(a, e, equal_nan=True):
        return f"{actual!r} is not {expected!r} in float32"
    a64, e64 = np.atleast_1d(np.asarray(actual, dtype=np.float64)), np.atleast_1d(np.asarray(expected, dtype=np.float64))
    with np.errstate(invalid="ignore"):
        close = np.isclose(a64, e64, rtol=RTOL, atol=0, equal_nan=True) | (a64 == e64)
    return None if close.all() else f"{actual!r} is not {expected!r} within {RTOL}"


# --- one mismatch finder per function: None when the module's function equals the page on every vector -------------------------------

def mismatch_log(m):
    for c in VECTORS["log"]:
        values, floor = m.log_color_values(np.asarray(c["values"], dtype=np.float64), c["floor"])
        want_values, want_floor = c["out"]["values"], c["out"]["floor"]
        if (floor is None) != (want_floor is None):
            return f"{c['case']}: floor {floor!r} vs {want_floor!r}"
        why = same_number(values, want_values) or (None if floor is None else same_number(floor, want_floor))
        if why:
            return f"{c['case']}: {why}"
    return None


def keep_of(m, c):
    """The points drawn apart from the outlier rule, as the page has them before it colours."""
    n = len(c["values"])
    x = c.get("x") or list(range(n))
    y = c.get("y", x)
    return m.drawn_points(x, y, color=c["values"], hide_nan=bool(c.get("hideNaN")), hide_outliers=False)["mask"]


def mismatch_domain(m):
    for c in VECTORS["domain"]:
        raw = c["values"]
        lo, hi = m.color_domain(raw if any(v is None for v in raw) else np.asarray(raw, dtype=np.float64), color_min=c.get("colorMin"), color_max=c.get("colorMax"),
                                center=bool(c.get("center")), log=bool(c.get("log")), units=c.get("units") or "drawn", keep=keep_of(m, c))
        why = same_number([lo, hi], [c["out"]["lo"], c["out"]["hi"]])
        if why:
            return f"{c['case']}: {why}"
    return None


def mismatch_drawn(m):
    for c in VECTORS["drawn"]:
        z = c.get("z") if c.get("zSetting", True) else None
        got = m.drawn_points(c["x"], c["y"], z=z, color=c.get("color"), colour_kind=c.get("kind", "numerical"), hide_nan=bool(c.get("hideNaN")),
                             hide_outliers=bool(c.get("hideOutliers")), color_min=c.get("colorMin"), color_max=c.get("colorMax"), center=bool(c.get("center")))
        want = c["out"]
        if list(map(bool, got["mask"])) != want["mask"]:
            return f"{c['case']}: mask {list(map(bool, got['mask']))} vs {want['mask']}"
        for key in ("drawn", "no_xyz", "no_color", "outliers", "color_nan", "color_outliers"):
            if got[key] != want[key]:
                return f"{c['case']}: {key} {got[key]} vs {want[key]}"
    return None


def mismatch_order(m):
    for c in VECTORS["order"]:
        got = m.draw_order(np.asarray(c["colors"], dtype=np.float64), scale=c.get("traceScale") or c["scale"], centred=bool(c.get("centred")),
                           color_min=c.get("colorMin"), color_max=c.get("colorMax"), by_color=c.get("byColor", True), three_d=bool(c.get("threeD")))
        got = np.asarray(got)
        if got.dtype != np.int64 or got.tolist() != c["out"]:
            return f"{c['case']}: order differs ({got.dtype}) at {next((i for i, (a, b) in enumerate(zip(got.tolist(), c['out'])) if a != b), '?')}"
    return None


def mismatch_range(m):
    for c in VECTORS["range"]:
        values = np.asarray(c["matrix"], dtype=np.float64).reshape(len(c["matrix"]), c["groups"])
        for bar in c["out"]:
            own = bar["key"] != "main"
            given = {} if own else {"color_min": c.get("min"), "color_max": c.get("max"), "center": c.get("center")}
            why = same_number(m.color_range(values, bar["rows"], **given), [bar["lo"], bar["hi"]])
            if why:
                return f"{c['case']} ({bar['key']!r}): {why}"
    return None


def mismatch_categorical(m):
    for c in VECTORS["categorical"]:
        out = c["out"]
        got = m.categorical_colours(c["values"], c.get("categories"), palette=c["palette"], stored=c.get("stored"),
                                    palette_colours=out["palette_colours"], default_colours=out["default_colours"],
                                    rank_of=c.get("rankOf"))
        if got["source"] != out["source"] or got["grouped"] != out["many"] or got["missing"] != out["missing"]:
            return f"{c['case']}: source/grouped/missing {got['source'], got['grouped'], got['missing']} vs {out['source'], out['many'], out['missing']}"
        if len(got["levels"]) != out["n_levels"]:
            return f"{c['case']}: {len(got['levels'])} levels vs {out['n_levels']}"
        if got["grouped"]:
            drawn = [(f"az-colour-group-{g['group']}", g["colour"], g["cells"]) for g in got["groups"]]
            want = [(t["group"], t["colour"], t["cells"]) for t in out["traces"]]
            if drawn != want:
                return f"{c['case']}: groups {drawn[:3]} vs {want[:3]}"
            for g, t in zip(got["groups"], out["traces"]):     # the legend entry names the first three levels by rank
                if not t["name"].startswith(", ".join(str(level) for level in g["levels"][:3])):
                    return f"{c['case']}: group {g['group']} names {g['levels'][:3]} vs {t['name']!r}"
        else:
            drawn = [(str(level), colour, cells) for level, colour, cells in zip(got["levels"], got["colours"], got["cells"]) if cells > 0]
            want = [(t["name"], t["colour"], t["cells"]) for t in out["traces"]]
            if drawn != want:
                return f"{c['case']}: {drawn[:3]} vs {want[:3]}"
    return None


MISMATCH = {"log_color_values": mismatch_log, "color_domain": mismatch_domain, "drawn_points": mismatch_drawn,
            "draw_order": mismatch_order, "color_range": mismatch_range, "categorical_colours": mismatch_categorical}


# --- the module ----------------------------------------------------------------------------------------------------------------------------

def test_every_rule_of_this_module_is_marked_at_its_version_on_its_function():
    ours = {k: v for k, v in REFERENCES.items() if v[1].__module__ == page.__name__}
    assert {k: (v[0], v[1].__name__) for k, v in ours.items()} == EXPECTED_RULES


def test_the_categorical_colours_function_is_the_reference_of_colour_categorical():
    assert REFERENCES["colour.categorical"] == (1, page.categorical_colours)


def test_the_module_imports_numpy_and_the_standard_library_only():
    tree = ast.parse(PAGE_PY.read_text())
    allowed = {"numpy", "math", "re", "typing", "__future__", "decimal", "collections", "itertools", "functools"}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            assert all(a.name.split(".")[0] in allowed for a in node.names), ast.dump(node)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                assert node.level == 1 and node.module is None and [a.name for a in node.names] == ["rule"], \
                    f"only `from . import rule` may import from the package: {ast.dump(node)}"
            else:
                assert node.module.split(".")[0] in allowed, ast.dump(node)


def test_the_rules_name_these_functions_in_the_registry():
    """The registry's ``reference`` of each rule is the function's name (rules.js)."""
    rules = (Path(__file__).resolve().parents[4] / "static" / "js" / "panels" / "schema" / "rules.js").read_text()
    for rule_id, (version, name) in EXPECTED_RULES.items():
        match = re.search(r"\['" + re.escape(rule_id) + rf"', rule\({version},.*?reference: '([a-z_]+)'", rules, re.S)
        assert match and match.group(1) == name, rule_id


def test_the_constants_are_the_pages():
    assert tuple(VECTORS["diverging_scales"]) == page.DIVERGING_SCALES
    assert VECTORS["group_colours"] == page.GROUP_COLOURS


# --- the functions, held to the page -----------------------------------------------------------------------------------------------------

def test_log_color_values_equal_the_page():
    assert mismatch_log(page) is None


def test_color_domain_equals_the_page():
    assert mismatch_domain(page) is None


def test_drawn_points_equal_the_page():
    assert mismatch_drawn(page) is None


def test_draw_order_equals_the_page():
    assert mismatch_order(page) is None


def test_color_range_equals_the_page():
    assert mismatch_range(page) is None


def test_categorical_colours_equal_the_page():
    assert mismatch_categorical(page) is None


def test_the_vectors_cover_what_the_rules_are_about():
    log, domain, drawn = VECTORS["log"], VECTORS["domain"], VECTORS["drawn"]
    assert any(0 in c["values"] for c in log) and any(c["floor"] for c in log) and any(c["out"]["floor"] is None for c in log)
    assert any(c.get("locked") and c.get("colorMin") is not None and c.get("colorMax") is None for c in domain)
    assert any(c.get("center") for c in domain) and any(c.get("hideOutliers") for c in domain)
    assert any(math.inf in c["values"] and any(isinstance(v, float) and math.isnan(v) for v in c["values"]) for c in domain)
    assert any(c["out"]["no_xyz"] and c["out"]["no_color"] for c in drawn)
    assert any(c["out"]["outliers"] for c in drawn)
    assert len({c["scale"] for c in VECTORS["order"]}) >= 4 and any(len(c["colors"]) > 1000 for c in VECTORS["order"])
    cases = lambda key, pred: any(pred(c) for c in VECTORS[key])     # noqa: E731
    assert cases("domain", lambda c: c.get("log") and c.get("hideOutliers") and c.get("units") == "data")      # Log with hide outliers
    assert cases("domain", lambda c: c.get("center") and c.get("colorMin") is not None and c.get("colorMax") is None)       # centred on one typed bound
    assert cases("domain", lambda c: c.get("lockedLimits"))                                                                # what an older set kept
    assert cases("domain", lambda c: math.isnan(c["out"]["lo"]) and math.isnan(c["out"]["hi"]))                            # no range
    assert cases("domain", lambda c: c.get("hideOutliers") and math.inf in c["values"] and c.get("colorMin") is not None)
    assert cases("drawn", lambda c: c.get("hideOutliers") and any(not (isinstance(v, float) and math.isfinite(v)) for v in c["x"]))
    assert cases("drawn", lambda c: c.get("hideOutliers") and c.get("center") and c["out"]["outliers"])
    assert cases("drawn", lambda c: c.get("hideOutliers") and any(abs(v) == math.inf for v in c["color"]))
    assert cases("order", lambda c: math.inf in c["colors"] and math.inf not in [-v for v in c["colors"]] and -math.inf not in c["colors"])
    assert cases("order", lambda c: -math.inf in c["colors"] and math.inf not in c["colors"])
    assert any(c["out"]["many"] for c in VECTORS["categorical"]) and any(c["out"]["source"] == "stored" for c in VECTORS["categorical"])


# --- derived another way, for the edges the vectors do not name --------------------------------------------------------------------------

def test_a_log_colour_is_log10_of_the_value_above_the_floor_and_of_the_floor_at_or_below_it():
    values, floor = page.log_color_values(np.array([0.0, 0.5, 1.0, 2.0, 100.0, np.nan]), 1.0)
    assert floor == 1.0
    assert values[:3].tolist() == [0.0, 0.0, 0.0] and values[3] == pytest.approx(math.log10(2)) and values[4] == 2.0 and math.isnan(values[5])


def test_the_page_accepts_numpy_arrays_and_lists_alike():
    a = page.draw_order(np.array([2.0, 1.0, np.nan]), scale="Viridis")
    b = page.draw_order([2.0, 1.0, math.nan], scale="Viridis")
    assert a.tolist() == b.tolist() == [2, 1, 0]


# --- one mutation of each function, which must make its equality check fail ---------------------------------------------------------------

def mutant(old, new):
    """``page.py`` with ``old`` (found once) replaced by ``new``, run as a module of its own."""
    source = PAGE_PY.read_text()
    assert source.count(old) == 1, f"{old!r} is in page.py {source.count(old)} times"
    assert source.count("from . import rule") == 1
    source = source.replace(old, new).replace("from . import rule", "rule = lambda *a: (lambda f: f)")
    namespace = {"__name__": "mutant"}
    exec(compile(source, "mutant_page.py", "exec"), namespace)

    class Module:
        pass
    for name in FUNCTIONS + ("DIVERGING_SCALES", "GROUP_COLOURS"):
        setattr(Module, name, staticmethod(namespace[name]) if name in FUNCTIONS else namespace[name])
    return Module


MUTATIONS = {
    "log_color_values: the floor is the largest positive value, not the least": (
        "log_color_values", "f = float(positive.min()) if positive.size else None", "f = float(positive.max()) if positive.size else None"),
    "log_color_values: an infinity stays": ("log_color_values", "np.where(np.isfinite(v), logs, math.nan)", "np.where(np.isnan(v), math.nan, logs)"),
    "color_domain: centred on the upper limit, not the larger |limit|": ("color_domain", "max(abs(low), abs(high))", "abs(high)"),
    "color_domain: a typed bound is read as the data's": (
        "color_domain", "low = float(color_min) if color_min is not None else float(shown.min())", "low = float(shown.min())"),
    "color_domain: a point that is not drawn counts": (
        "color_domain", "np.isfinite(v) if keep is None else np.isfinite(v) & np.asarray(keep, dtype=bool)", "np.isfinite(v)"),
    "color_domain: a bound in data units is not read as log10": ("color_domain", 'if units == "data":', "if False:"),
    "drawn_points: the outlier rule drops a missing colour": (
        "drawn_points", "inside = ~np.isfinite(c) | ((c >= low) & (c <= high))", "inside = (c >= low) & (c <= high)"),
    "drawn_points: the range is over every point, drawn or not": ("drawn_points", "center, keep=coords & valid)", "center)"),
    "drawn_points: Center does not widen the range": ("drawn_points", "color_domain(c, color_min, color_max, center,", "color_domain(c, color_min, color_max, False,"),
    "drawn_points: an infinite colour is one to Hide NaN": ("drawn_points", "valid = np.isfinite(c)", "valid = ~np.isnan(c)"),
    "draw_order: missing values last": ("draw_order", "key = np.where(finite, key, -math.inf)", "key = np.where(finite, key, math.inf)"),
    "draw_order: ties in reverse point order": (
        "draw_order", 'return np.argsort(key, kind="stable").astype(np.int64)',
        'return (v.size - 1 - np.argsort(key[::-1], kind="stable")).astype(np.int64)'),
    "color_range: symmetric by the high end only": (
        "color_range", "half = max(abs(high - center), abs(center - low))", "half = abs(high - center)"),
    "p4a draw_order: the range keeps -Infinity": (
        "draw_order", "low = float(v[finite].min()) if finite.any() else math.inf", "low = float(np.nanmin(v)) if not np.isnan(v).all() else math.inf"),
    "p4b draw_order: the range keeps +Infinity": (
        "draw_order", "high = float(v[finite].max()) if finite.any() else -math.inf", "high = float(np.nanmax(v)) if not np.isnan(v).all() else -math.inf"),
    "categorical_colours: ties in cells ranked by the later category": (
        "categorical_colours", "key=lambda i: (-cells[i], i)", "key=lambda i: (-cells[i], -i)"),
    "categorical_colours: stored colours that are too few are used": (
        "categorical_colours", "len(colours) < n or not n > 0", "len(colours) < 1 or not n > 0"),
    "m1 categorical_colours: an unranked level counts up from the number of ranked levels": (
        "categorical_colours", "    unranked = n\n    rank, group, present", "    unranked = n if rank_of is None else len(rank_of)\n    rank, group, present"),
}


#: the EXACT name of the case each review mutation must fail on, the first failure of the function's vectors (the failure text starts with it)
KILLED_BY = {
    "m1 categorical_colours: an unranked level counts up from the number of ranked levels":
        "a drawn value the ranking lacks takes a rank after the levels of the plot, not after the ranked ones (the ranking holds two levels not drawn)",
    "p4a draw_order: the range keeps -Infinity": "a -Infinity among finite values",
    "p4b draw_order: the range keeps +Infinity": "a +Infinity among finite values: not in the range, so the range stays finite and it comes first",
}


def test_the_case_names_are_unique_and_every_killed_by_names_one_case_exactly():
    for key in ("log", "domain", "drawn", "order", "range", "categorical"):
        names = [c["case"] for c in VECTORS[key]]
        assert len(names) == len(set(names)), f"{key}: a case name occurs twice"
    all_names = {c["case"] for key in ("domain", "drawn", "order", "log", "categorical") for c in VECTORS[key]}
    assert all(name in all_names for name in KILLED_BY.values())


@pytest.mark.parametrize("mutation", list(MUTATIONS))
def test_a_mutation_of_the_function_makes_its_equality_fail(mutation):
    name, old, new = MUTATIONS[mutation]
    assert MISMATCH[name](page) is None                                       # the function as it is passes
    found = MISMATCH[name](mutant(old, new))
    assert found is not None, f"{mutation}: the vectors did not notice"
    if mutation in KILLED_BY:                                                 # the first failure is the case written for it, by its whole name
        assert found.startswith(KILLED_BY[mutation] + ": "), f"{mutation}: failed on {found!r}, not on {KILLED_BY[mutation]!r}"


def test_a_mutation_that_changes_nothing_changes_no_result():
    """The negative control of the mutation tests: the harness itself leaves every function as the module has it."""
    unchanged = mutant("import numpy as np", "import numpy as np")
    for name in FUNCTIONS:
        assert MISMATCH[name](unchanged) is None, name


def test_every_function_has_a_mutation():
    assert {name for name, _, _ in MUTATIONS.values()} == set(FUNCTIONS)
