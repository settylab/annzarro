"""Colour and position oracle walks for the Cell Plot (0.9.1, s17): the figure against the DATASET, point by point.

Every drawn point carries its cell's name; its x, y, z and numeric colour (and a categorical colour's trace name) must equal what the
fixture holds for that cell (color_oracle.py), after EVERY edit of a seeded random walk. Unlike test_render_drift.py nothing is compared
with another render, so a bug an edited and a fresh plot share is still found.

ANNZARRO_ORACLE_SEEDS / ANNZARRO_ORACLE_STEPS set the walk (default 3 seeds x 10 steps; a long run uses more).
"""
import os
import random

import pytest

from annzarro.tests.browser import color_oracle as oracle
from annzarro.tests.browser.test_render_drift import (  # noqa: F401  (fixtures and the walk's pieces)
    CELL_PLOT_VOCABULARY, CP, SCORE, OBS, UMAP, WIDE, TILE, _axis, _cell_plot, _click, _focus_gene, _menu_control, _subset,
    _table_search, GENES as GENES_FOCUS, browser, served, served_large)

SEEDS = int(os.environ.get("ANNZARRO_ORACLE_SEEDS", "3"))
STEPS = int(os.environ.get("ANNZARRO_ORACLE_STEPS", "10"))
SEED_BASE = int(os.environ.get("ANNZARRO_ORACLE_BASE", "9000"))

NUMERIC_COLOUR = [OBS("score"), OBS("depth"), OBS("pseudotime"), OBS("signed"), {"type": "layer", "key": "logged", "column": ""},
                  {"type": "layer", "key": "X", "column": ""}, {"type": "layer", "key": "counts", "column": ""}]

# weighted toward what the operator named: numeric colour changes, axes, subsets, the table, switching back and forth
_MINE = (
    [lambda r: (lambda f: (f"colour {f['type']} {f['key']}", _axis(CP, "color", f)))(r.choice(NUMERIC_COLOUR))] * 4
    + [lambda r: (lambda f: (f"colour {f['key']}", _axis(CP, "color", f)))(r.choice([OBS("cell_type"), OBS("condition")]))] * 2
    + [lambda r: (lambda f: (f"x {f['type']} {f['key']} {f['column']}", _axis(CP, "x", f)))(r.choice([UMAP(0), UMAP(1), WIDE(2), WIDE(5), OBS("score"), OBS("depth")]))] * 2
    + [lambda r: (lambda f: (f"y {f['type']} {f['key']} {f['column']}", _axis(CP, "y", f)))(r.choice([UMAP(1), UMAP(0), WIDE(3), WIDE(7), OBS("depth"), OBS("signed")]))] * 2
    + [lambda r: (lambda n: (f"subset {n}", _subset(n)))(r.choice([200, 300, 600, None]))] * 2
    + [lambda r: ("undo (toolbar)", _click(f"#plot-undo-{CP}"))])
ORACLE_VOCABULARY = _MINE * 3 + CELL_PLOT_VOCABULARY

# the operator's report: numeric colour changed back and forth, then cells wrong until a table is selected; the walk of the
# options that change WHICH points are drawn or in what ORDER (hide NaN / outliers, sort, table, subset, range), with colour edits between
_TABLE = "cell-table-D"
_FOCUS = (
    [lambda r: (lambda f: (f"colour {f['type']} {f['key']}", _axis(CP, "color", f)))(r.choice(NUMERIC_COLOUR))] * 6
    + [lambda r: ("colour none", _axis(CP, "color", {"type": "none", "key": "", "column": ""}))]
    + [lambda r: ("hide NaN", _menu_control(CP, "hide-nan", "toggle"))] * 2
    + [lambda r: ("hide outliers", _menu_control(CP, "hide-outliers", "toggle"))] * 2
    + [lambda r: ("sort by colour", _menu_control(CP, "sort-by-color", "toggle"))] * 2
    + [lambda r: (lambda v: (f"colour min {v}", _menu_control(CP, "color-min", "fill", v)))(r.choice(["-1", "0", "0.5", "2", ""]))] * 2
    + [lambda r: (lambda v: (f"colour max {v}", _menu_control(CP, "color-max", "fill", v)))(r.choice(["1", "3", "6", ""]))] * 2
    + [lambda r: (lambda v: (f"table filter {v}", _menu_control(CP, "table-filter", "select", v)))(r.choice([_TABLE, "none"]))] * 2
    + [lambda r: ("remove cells not in the table", _menu_control(CP, "remove-non-table-entries", "toggle"))]
    + [lambda r: (lambda t: (f"table search {t!r}", _table_search(t)))(r.choice(["B cell", "T cell", "cell", ""]))]
    + [lambda r: (lambda n: (f"subset {n}", _subset(n)))(r.choice([100, 300, 600, None]))]
    + [lambda r: (lambda g: (f"focus gene {g}", _focus_gene(g)))(r.choice(GENES_FOCUS))]
    + [lambda r: ("undo (toolbar)", _click(f"#plot-undo-{CP}"))]
    + [lambda r: ("log colour", _menu_control(CP, "log-color", "toggle"))]
    + [lambda r: (lambda f: (f"x {f['key']} {f['column']}", _axis(CP, "x", f)))(r.choice([UMAP(0), UMAP(1), WIDE(2), OBS("score")]))]
    + [lambda r: (lambda f: (f"y {f['key']} {f['column']}", _axis(CP, "y", f)))(r.choice([UMAP(1), UMAP(0), WIDE(3), OBS("depth")]))]
    + [lambda r: ("3D (toolbar)", _menu_control(CP, "z-axis-toggle", "toggle"))])

def _hover(seed):
    """Every other walk has a hover column on: its labels are per-point arrays too (f18's review)."""
    return {"hoverInfo": [{"type": "obs", "key": "cell_type"}]} if seed % 2 else {}


READ_STATE = """(id) => { const p = window.PanelManager.getPanel(id);
  return import('/static/js/data-manager.js').then((m) => ({ config: JSON.parse(JSON.stringify(p.getConfig())), gene: m.DataManager.getFocusedGene ? m.DataManager.getFocusedGene() : null })); }"""


def mismatches(page, pid=CP):
    state = page.evaluate(READ_STATE, pid)
    read = page.evaluate(oracle.READ, TILE.format(pid))
    return oracle.check(read, state["config"], state["gene"]), state, read


def run_walk(h, rng, steps, label, vocabulary=None):
    vocabulary = vocabulary or ORACLE_VOCABULARY
    done, bad = [], None
    stats = {"colour_checked": 0}
    try:
        tries = 0
        while len(h.steps) < steps and tries < steps * 6 and bad is None:
            tries += 1
            name, act = rng.choice(vocabulary)(rng)
            if h.step(name, act):
                done.append(name)
                found, state, read = mismatches(h.page)
                stats["colour_checked"] += sum(len(t["color"]) for t in read["traces"] if t["color"] and t["cd"]) if read else 0
                if found:
                    dump = os.environ.get("ANNZARRO_ORACLE_DUMP")
                    if dump:
                        import json
                        with open(os.path.join(dump, label.replace(" ", "_").replace(",", "") + ".json"), "w") as fh:
                            json.dump({"steps": done, "state": state, "read": read, "found": found}, fh)
                    bad = (name, found, state["config"].get("color"), state["gene"], {a: state["config"].get(a) for a in ("x", "y", "z")})
    finally:
        h.close()
    print(f"{label}: {len(done)} steps, {stats['colour_checked']} numeric colour values checked\n  " + "\n  ".join(done))
    assert bad is None, f"{label}: wrong data after step {len(done)} {bad[0]!r}\nsteps:\n  " + "\n  ".join(done) + f"\nmismatches: {bad[1]}\ncolour config: {bad[2]} gene: {bad[3]}\naxes: {bad[4]}"


@pytest.mark.parametrize("seed", range(SEEDS))
def test_cell_plot_matches_the_dataset(browser, served, seed):
    h = _cell_plot(browser, served, **_hover(seed))
    found, _, read = mismatches(h.page)
    assert not found, f"the first draw is wrong: {found}"
    run_walk(h, random.Random(SEED_BASE + seed), STEPS, f"cell plot, seed {seed}")


@pytest.mark.parametrize("seed", range(SEEDS))
def test_cell_plot_numeric_colour_walk(browser, served, seed):
    h = _cell_plot(browser, served, **_hover(seed))
    run_walk(h, random.Random(SEED_BASE + 500 + seed), STEPS, f"cell plot numeric, seed {seed}", _FOCUS)


def test_the_oracle_sees_a_permuted_colour_and_a_swapped_axis():
    """Sensitivity: the oracle must fail when colours or positions are assigned to the wrong cells."""
    import numpy as np
    names = [f"CELL{i:04d}" for i in range(1200)]
    score = oracle.DATA.obs["score"].to_numpy().astype(float)
    umap = oracle.DATA.obsm["X_umap"].astype(float)
    config = {"x": {"type": "obsm", "key": "X_umap", "column": "0"}, "y": {"type": "obsm", "key": "X_umap", "column": "1"},
              "color": {"type": "obs", "key": "score", "column": ""}}

    def read(colour, x, y):
        return {"traces": [{"i": 0, "type": "scattergl", "name": "Points", "visible": True, "cd": names, "x": list(x), "y": list(y), "z": None,
                            "color": list(colour)}], "regl": None, "large": False}
    assert oracle.check(read(score, umap[:, 0], umap[:, 1]), config, None) == []
    assert oracle.check(read(np.roll(score, 1), umap[:, 0], umap[:, 1]), config, None)       # colours moved one cell
    assert oracle.check(read(score, umap[:, 1], umap[:, 1]), config, None)                   # an axis's values on the other
    assert oracle.check(read(score, np.roll(umap[:, 0], 5), umap[:, 1]), config, None)       # positions shifted


OUT_OF_STEP = "Cell Plot arrays out of step"       # what the app logs (console.error) when it finds its own per-point arrays disagree


def watch(h):
    """Collect the app's own out-of-step reports: the app repaired or redrew, but it was a bug, so the test fails."""
    h.page.out_of_step = []
    h.page.on("console", lambda m: h.page.out_of_step.append(m.text) if m.type == "error" and OUT_OF_STEP in m.text else None)
    return h


def _steps(h, steps, label):
    done = []
    watch(h)
    try:
        for name, act in steps:
            if h.step(name, act):
                done.append(name)
                found, state, read = mismatches(h.page)
                found = found + list(h.page.out_of_step)
                assert not found, f"{label}: wrong data after {name!r}\nsteps: {done}\nmismatches: {found}"
    finally:
        h.close()


# found by the numeric walk (seed 15, 0.9.0 and 0.9.1): hide outliers cuts the points drawn, then a log colour restyles the whole column
RISKY = {
    "log-colour-while-outliers-hidden": [("colour obs depth", _axis(CP, "color", OBS("depth"))), ("colour max 1", _menu_control(CP, "color-max", "fill", "1")),
                                         ("hide outliers", _menu_control(CP, "hide-outliers", "toggle")), ("log colour", _menu_control(CP, "log-color", "toggle"))],
    "log-colour-while-nan-hidden": [("colour obs pseudotime", _axis(CP, "color", OBS("pseudotime"))), ("hide NaN", _menu_control(CP, "hide-nan", "toggle")),
                                    ("log colour", _menu_control(CP, "log-color", "toggle"))],
    "axis-change-while-nan-hidden": [("colour obs pseudotime", _axis(CP, "color", OBS("pseudotime"))), ("hide NaN", _menu_control(CP, "hide-nan", "toggle")),
                                     ("x obsm X_wide 2", _axis(CP, "x", WIDE(2)))],
    "colour-then-axis-while-nan-hidden": [("hide NaN", _menu_control(CP, "hide-nan", "toggle")), ("colour obs pseudotime", _axis(CP, "color", OBS("pseudotime"))),
                                          ("x obsm X_wide 2", _axis(CP, "x", WIDE(2))), ("y obsm X_wide 3", _axis(CP, "y", WIDE(3)))],
    "axis-change-while-nan-hidden-in-a-subset": [("subset 100", _subset(100)), ("colour obs pseudotime", _axis(CP, "color", OBS("pseudotime"))),
                                                 ("hide NaN", _menu_control(CP, "hide-nan", "toggle")), ("x obsm X_wide 2", _axis(CP, "x", WIDE(2)))],
    "colour-back-and-forth-while-outliers-hidden": [("colour obs depth", _axis(CP, "color", OBS("depth"))), ("colour max 1", _menu_control(CP, "color-max", "fill", "1")),
                                                    ("hide outliers", _menu_control(CP, "hide-outliers", "toggle")), ("colour obs score", _axis(CP, "color", OBS("score"))),
                                                    ("colour obs depth", _axis(CP, "color", OBS("depth")))],
}


@pytest.mark.parametrize("name", sorted(RISKY))
def test_cell_plot_risky_data_sequence(browser, served, name):
    _steps(_cell_plot(browser, served), RISKY[name], name)


# f18's audit (audit-color-misassignment.md): a missing value on an axis (pseudotime has 20 NaN) makes the mask drop cells the full draw kept
_NAN_AXES = {"x": OBS("pseudotime"), "y": OBS("score"), "color": OBS("depth")}
_SCALE = lambda v: ("colour map " + v, _menu_control(CP, "color-scale", "select", v))   # noqa: E731
def _together(*acts):
    """Several edits one after another with no wait for the plot between them."""
    def act(page):
        for a in acts:
            a(page)
    return act


RISKY_CONFIG = {
    "r1-axis-nan-then-reverse": (_NAN_AXES, [("reverse colour map", _menu_control(CP, "reverse-colormap", "toggle"))]),
    "r1-axis-nan-then-scale": (_NAN_AXES, [_SCALE("Reds"), ("reverse colour map", _menu_control(CP, "reverse-colormap", "toggle"))]),
    "r1-axis-nan-then-strong-on-top": (_NAN_AXES, [("sort by colour", _menu_control(CP, "sort-by-color", "toggle")),
                                                  ("sort by colour", _menu_control(CP, "sort-by-color", "toggle"))]),
    "r1-axis-nan-then-log": (_NAN_AXES, [("log colour", _menu_control(CP, "log-color", "toggle"))]),
    "r1-axis-nan-then-center": (_NAN_AXES, [("centre at 0", _click(f"#center-colormap-{CP}"))]),
    "r2-axis-nan-then-y": (_NAN_AXES, [("y obsm X_umap 0", _axis(CP, "y", UMAP(0))), ("y obs depth", _axis(CP, "y", OBS("depth")))]),
    "r2-axis-without-nan-then-axis-with-nan": ({"x": UMAP(0), "y": UMAP(1), "color": OBS("depth")},
                                              [("x obs pseudotime", _axis(CP, "x", OBS("pseudotime"))), ("colour obs score", _axis(CP, "color", OBS("score")))]),
    "r3-hide-nan-categorical-to-numeric-then-reverse": ({"color": OBS("cell_type")},
                                                       [("hide NaN", _menu_control(CP, "hide-nan", "toggle")), ("colour obs pseudotime", _axis(CP, "color", OBS("pseudotime"))),
                                                        ("reverse colour map", _menu_control(CP, "reverse-colormap", "toggle"))]),
    "r4-outliers-then-center": ({"color": OBS("signed")}, [("colour min -0.5", _menu_control(CP, "color-min", "fill", "-0.5")),
                                                           ("colour max 0.2", _menu_control(CP, "color-max", "fill", "0.2")),
                                                           ("hide outliers", _menu_control(CP, "hide-outliers", "toggle")),
                                                           ("centre at 0", _click(f"#center-colormap-{CP}"))]),
    # f18's review of the first fix
    "review-no-colour-then-axis-with-nan": ({"color": {"type": "none", "key": "", "column": ""}, "x": UMAP(0), "y": OBS("score")},
                                           [("x obs pseudotime", _axis(CP, "x", OBS("pseudotime")))]),
    "review-hover-column-then-mask-change": ({"hoverInfo": [{"type": "obs", "key": "cell_type"}], "color": OBS("pseudotime"), "x": UMAP(0), "y": UMAP(1)},
                                             [("hide NaN", _menu_control(CP, "hide-nan", "toggle")), ("hide NaN", _menu_control(CP, "hide-nan", "toggle")),
                                              ("reverse colour map", _menu_control(CP, "reverse-colormap", "toggle"))]),
    # R6: a gene score is a Float32Array; Hide outliers did nothing for it until Log made it a plain array
    "r6-gene-score-outliers-lock-then-log": ({"color": SCORE("mean")}, [("hide outliers", _menu_control(CP, "hide-outliers", "toggle")),
                                                                     ("colour max 0.5", _menu_control(CP, "color-max", "fill", "0.5")),
                                                                     ("lock range", _menu_control(CP, "lock-range", "toggle")),
                                                                     ("log colour", _menu_control(CP, "log-color", "toggle")),
                                                                     ("reverse colour map", _menu_control(CP, "reverse-colormap", "toggle"))]),
    # R6 again, aimed: Hide outliers cuts nothing from a typed (gene score) colour until Log makes it a plain array; a locked range keeps its bounds
    "r6-gene-score-locked-cut-then-log": ({"color": SCORE("zscore_mean")}, [("colour max 0", _menu_control(CP, "color-max", "fill", "0")),
                                                                         ("lock range", _menu_control(CP, "lock-range", "toggle")),
                                                                         ("hide outliers", _menu_control(CP, "hide-outliers", "toggle")),
                                                                         ("log colour", _menu_control(CP, "log-color", "toggle"))]),
    # R7: the 3D toggle and a colour change in one task (a full load and a partial together)
    "r7-3d-and-colour-in-one-task": ({"color": OBS("score")}, [("3D toggle and colour obs depth together", _together(_menu_control(CP, "z-axis-toggle", "toggle"), _axis(CP, "color", OBS("depth")))),
                                                              ("3D toggle and colour obs pseudotime together", _together(_menu_control(CP, "z-axis-toggle", "toggle"), _axis(CP, "color", OBS("pseudotime"))))]),
    "r5-outliers-clear-max-then-scale": ({"color": OBS("depth")}, [("colour max 1", _menu_control(CP, "color-max", "fill", "1")),
                                                                  ("hide outliers", _menu_control(CP, "hide-outliers", "toggle")),
                                                                  ("colour max cleared", _menu_control(CP, "color-max", "fill", "")), _SCALE("Reds"),
                                                                  ("reverse colour map", _menu_control(CP, "reverse-colormap", "toggle"))]),
}


@pytest.mark.parametrize("name", sorted(RISKY_CONFIG))
def test_cell_plot_audit_reproductions(browser, served, name):
    extra, steps = RISKY_CONFIG[name]
    _steps(_cell_plot(browser, served, **extra), steps, name)


@pytest.mark.parametrize("seed", range(SEEDS))
def test_cell_plot_3d_matches_the_dataset(browser, served, seed):
    """The same walks with a z axis: scatter3d traces carry z beside x, y and colour."""
    h = _cell_plot(browser, served, z=WIDE(4), **_hover(seed))
    found, _, _ = mismatches(h.page)
    assert not found, f"the first 3D draw is wrong: {found}"
    run_walk(h, random.Random(SEED_BASE + 800 + seed), STEPS, f"cell plot 3D, seed {seed}", _FOCUS)


@pytest.mark.parametrize("seed", range(SEEDS))
def test_large_plot_matches_the_dataset(browser, served_large, seed):
    """Large-plot mode (above 10 points here): typed buffers, no names; positions and groups are checked through the cells' x/y."""
    h = _cell_plot(browser, served_large)
    found, _, read = mismatches(h.page)
    assert read["large"], "the plot is drawn in large-plot mode"
    assert not found, f"the first large draw is wrong: {found}"
    run_walk(h, random.Random(SEED_BASE + 900 + seed), STEPS, f"large cell plot, seed {seed}", _FOCUS)


def test_the_large_oracle_sees_a_wrong_group_and_a_foreign_position():
    import numpy as np
    umap = oracle.DATA.obsm["X_umap"].astype(np.float32)
    ct = oracle.DATA.obs["cell_type"].astype(str).to_numpy()
    config = {"x": {"type": "obsm", "key": "X_umap", "column": "0"}, "y": {"type": "obsm", "key": "X_umap", "column": "1"},
              "color": {"type": "obs", "key": "cell_type", "column": ""}}

    def trace(i, name, rows, dx=0.0):
        return {"i": i, "name": name, "cd": None, "x": [float(umap[r, 0]) + dx for r in rows], "y": [float(umap[r, 1]) for r in rows],
                "z": None, "color": None, "visible": True}
    b = [i for i in range(1200) if ct[i] == "B cell"][:20]
    t = [i for i in range(1200) if ct[i] == "T cell"][:20]
    good = {"traces": [trace(0, "B cell", b), trace(1, "T cell", t)], "regl": None, "large": True}
    assert oracle.check(good, config, None) == []
    swapped = {"traces": [trace(0, "B cell", t), trace(1, "T cell", b)], "regl": None, "large": True}
    assert oracle.check(swapped, config, None), "points drawn in another category's trace"
    shifted = {"traces": [trace(0, "B cell", b, dx=0.5)], "regl": None, "large": True}
    assert oracle.check(shifted, config, None), "positions that are no cell's"
