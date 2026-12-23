"""What tests/integration/test_export_present_state.py needs: the store, the documents, the right numbers (numpy on the store's own arrays, never
AnnZarro's evaluator or server), and the real command run on a server that answers late (held_answers/sitecustomize.py).

The table T keeps the cells of ``group_b`` and the gene table V the genes of the set ``low``, so every panel behind them has one right answer, and
another one for a table that has not been filtered yet, or has no rows yet.
"""
import json
import os
import re
import subprocess
import sys
import time

import numpy as np
import pandas as pd

from annzarro.tests import zarr_compat
from annzarro.tests.core.gene_score_store import FIXTURE, _write_matrix
from annzarro.tests.core.grouping_store import _enc, _write_obs

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
HOLD = os.path.join(HERE, "held_answers")

# --- the store ---------------------------------------------------------------------------------------------------------------------------

NX, NY, N_GENES = 60, 40, 30                                # the cells lie on a grid, so that each is found again in a picture
N = NX * NY
GROUPS = ["group_a", "group_b", "group_c"]
GENES = [f"gene_{i:02d}" for i in range(N_GENES)]


def beside_pytest(make):
    """``make()``, once more when it copied the environment in the moment pytest took PYTEST_CURRENT_TEST out of it: pytest does so after each step of a
    test, beside the threads of a pool. A copy lists the names first and reads the values then."""
    while True:
        try:
            return make()
        except KeyError as error:
            if error.args != ("PYTEST_CURRENT_TEST",):
                raise


def _data():
    rng = np.random.default_rng(1)
    code = rng.permutation(np.repeat([0, 1, 2], [1100, 800, 500]))
    run = rng.integers(0, 2, N)
    obs = pd.DataFrame({
        "population": pd.Categorical.from_codes(code, GROUPS), "batch": pd.Categorical.from_codes(run, ["run_1", "run_2"]),
        "measure": np.round(rng.normal(code * 4.0, 1.0), 3), "depth": np.round(rng.normal(10 - code * 3.0, 1.0), 3),
    }, index=[f"cell_{i:04d}" for i in range(N)])
    rate = np.ones((N, N_GENES))
    rate[:, :6] = np.array([0.3, 3.0, 1.0])[code][:, None]
    rate[:, 6:12] = np.array([3.0, 0.3, 1.0])[code][:, None]
    var = pd.DataFrame({"set": pd.Categorical(["low"] * 6 + ["high"] * 6 + ["none"] * (N_GENES - 12))}, index=GENES)
    return obs, var, rng.poisson(rate).astype(np.float32)


OBS, VAR, X = _data()
UMAP = np.c_[np.arange(N) % NX, np.arange(N) // NX].astype(np.float32)
LOADS = np.c_[np.arange(N_GENES) % 6, np.arange(N_GENES) // 6].astype(np.float32)

IN_T = (OBS["population"] == "group_b").to_numpy()          # the cells table T keeps
RUN_1 = (OBS["batch"] == "run_1").to_numpy()
IN_V = (VAR["set"] == "low").to_numpy()                     # the genes gene table V keeps


#: columns of the wide embedding: the server charges a column of an embedding the whole matrix, so this one is over the light lane's 5 s (gene_score.LIGHT_LANE_S)
WIDE = 600_000


def write_store(path, wide=False):
    """The store; ``wide`` adds the embedding X_wide, whose first column is ``depth`` and whose other columns are empty (no chunk of them is written)."""
    import shutil
    shutil.copytree(FIXTURE, path)
    root = zarr_compat.open_group(str(path), mode="r+")
    for name in ("X", "obs", "var", "obsm", "varm", "layers", "obsp", "varp"):
        if name in root:
            del root[name]
    _write_matrix(root, "X", X, "csr", chunks=1024)
    for name in ("layers", "obsp", "varp"):
        _enc(root.create_group(name), "dict", "0.1.0")
    _write_obs(root, OBS)
    var = _enc(root.create_group("var"), "dataframe", "0.2.0")
    var.attrs["_index"], var.attrs["column-order"] = "_index", ["set"]
    _enc(zarr_compat.write_strings(var, "_index", GENES), "string-array", "0.2.0")
    kind = _enc(var.create_group("set"), "categorical", "0.2.0")
    kind.attrs["ordered"] = False
    zarr_compat.write_array(kind, "codes", VAR["set"].cat.codes.to_numpy().astype(np.int8), chunks=(64,))
    _enc(zarr_compat.write_strings(kind, "categories", list(VAR["set"].cat.categories)), "string-array", "0.2.0")
    for name, key, value in (("obsm", "X_umap", UMAP), ("varm", "loads", LOADS)):
        group = _enc(root.create_group(name), "dict", "0.1.0")
        _write_matrix(group, key, value, "dense", chunks=1024)
        if wide and name == "obsm":
            column = _enc(zarr_compat.new_array(group, "X_wide", shape=(N, WIDE), chunks=(N, 100), dtype="float32", fill_value=0.0), "array", "0.2.0")
            column[:, 0] = OBS["depth"].to_numpy().astype(np.float32)
    zarr_compat.consolidate(str(path))
    return str(path)


# --- the command ---------------------------------------------------------------------------------------------------------------------------

#: the questions whose answers are drawn, the ones that ask what a change would cost, and both; with ``read`` only those about tables that have their rows,
#: so a rule holds the question that decides, however many were asked before it
COMPUTES = {"path": "/data/(cell_groups|gene_score)$", "not_body": '"estimate_only": ?true'}
ESTIMATES = {"path": "/data/(cell_groups|gene_score)$", "body": '"estimate_only": ?true'}
DECIDES = {**COMPUTES, "read": True}
#: only the table itself is late, every other answer is quick: its columns, or all it is made of (columns, names and the rows)
COLUMNS_LATE = [{"path": "/data/(obs|var)$", "delay": 2}]
ROWS_LATE = [{"path": "/data/(obs|var|names|cells|genes|by_path|paginated)", "delay": 4}]
CHECKS = {**ESTIMATES, "read": True}
ANY = {"path": COMPUTES["path"], "read": True}


#: drawn from the store's columns alone: the page asks for no groups and no score, so no such answer can be late
NO_QUESTION = {"cell-mask", "cell-table-colour", "cell-mask-removed", "cell-plain", "gene-mask"}
#: coloured by a score of named genes: it reads no column of cells or genes
NO_COLUMN = {"cell-score"}


def rules_for(case, rules):
    """The rules that this case has an answer for; [] when there is nothing to hold, and then there is no such test."""
    return [r for r in rules if not (case in NO_QUESTION and r["path"] == COMPUTES["path"]) and not (case in NO_COLUMN and r["path"] == COLUMNS_LATE[0]["path"])]


def was_held(requests, rules):
    """Fails unless EVERY rule was used, and every answer a rule took came as late as the rule says, never came, or was the refusal it names."""
    done = {r["number"]: r for r in requests if r["at"] != "asked"}
    held = [r for r in requests if r["at"] == "asked" and r["held"]]
    unused = [rule for i, rule in enumerate(rules) if not any(r["rule"] == i for r in held)]
    assert not unused, f"the test names an answer that it did not hold, so it does not show what it says: {unused}"
    for r in held:
        rule, end = rules[r["rule"]], done.get(r["number"])
        late = end["t"] - r["t"] if end else float("inf")
        least = 5 if rule.get("hang") else rule.get("delay", 0) - 0.05
        assert late >= least, f"the answer of {r['path']} was to be held ({r['held']}) and came after {late:.2f} s"
        assert not rule.get("status") or (end and end["at"] == "refused"), f"the answer of {r['path']} was to be a refusal and was {end}"


def overtaken(requests):
    """Whether a question about the plot's numbers was answered after one that was asked later."""
    asked = [(r["number"], r["path"]) for r in requests if r["at"] == "asked" and re.search(COMPUTES["path"], r["path"]) and not re.search(ESTIMATES["body"], r["body"])]
    done = {r["number"]: r["t"] for r in requests if r["at"] != "asked"}
    return any(a < b and p == q and a in done and b in done and done[a] > done[b] for a, p in asked for b, q in asked)


class Export:
    """One run of ``annzarro export``: ``rc``, ``said`` (its messages), ``files`` (what it left in its folder) and ``svg`` (the figure's text)."""

    def __init__(self, work, store, name, document, panel, rules, timeout=60, config=None):
        folder = os.path.join(str(work), name)
        self.out, self.log = os.path.join(folder, "out"), os.path.join(folder, "requests.jsonl")
        os.makedirs(self.out)
        paths = {k: os.path.join(folder, k) for k in ("set.json", "rules.json", "site.yaml")}
        with open(paths["set.json"], "w") as f:
            json.dump(document, f)
        with open(paths["rules.json"], "w") as f:
            json.dump(rules, f)
        more = []
        if config:
            with open(paths["site.yaml"], "w") as f:
                f.write(config)
            more = ["--config", paths["site.yaml"]]
        env = dict(beside_pytest(lambda: dict(os.environ)), PYTHONPATH=os.pathsep.join([HOLD, REPO, os.environ.get("PYTHONPATH", "")]),
                   AZ_HOLD=paths["rules.json"], AZ_HOLD_LOG=self.log, ANNZARRO_HOME=os.path.join(folder, "home"))
        began = time.time()
        done = subprocess.run([sys.executable, "-m", "annzarro.cli", "export", store, "--panel-set", paths["set.json"], "--panels", panel, "--format", "svg",
                               "--out", self.out + os.sep, "--timeout", str(timeout), "--no-sandbox", *more], cwd=folder, env=env, capture_output=True, text=True, encoding="utf-8", timeout=timeout * 4 + 120)
        self.seconds, self.rc, self.said = time.time() - began, done.returncode, done.stdout + done.stderr
        self.files = sorted(os.listdir(self.out))

    @property
    def svg(self):
        assert self.rc == 0 and len(self.files) == 1, f"the export ended with {self.rc} and wrote {self.files}:\n{self.said[-1500:]}"
        with open(os.path.join(self.out, self.files[0]), encoding="utf-8") as f:
            return f.read()

    def held(self):
        """The requests a rule was used on, but for those that only read columns late (``delay`` on the store's own data)."""
        return [r for r in self.requests() if r.get("held") and (r["held"] != "delay")]

    def requests(self):
        if not os.path.exists(self.log):
            return []
        with open(self.log) as f:
            return [json.loads(line) for line in f]


# --- the documents ---------------------------------------------------------------------------------------------------------------------------

T, G, V, S = "cell-table-T", "cell-grouping-G", "gene-table-V", "gene-signature-S"
COUNT, CELLS, GENE, DOTS = "cell-count-P", "cell-plot-P", "gene-plot-P", "cell-gene-P"
SIZE = {"exportWidth": 900, "exportHeight": 600, "scaleExport": False}


def column(kind, key, **more):
    return {"type": kind, "key": key, "column": "", **more}


def source(key, **binning):
    return {"source": {"type": "obs", "key": key}, **({"binning": binning} if binning else {})}


def rows_where(name, stored, condition, kind, *value):
    return {"searchBuilderEnabled": True, "searchBuilderConfig": {"logic": "AND", "criteria": [
        {"condition": condition, "data": name, "origData": stored, "type": kind, "value": list(value)}]}}


def panel_set(*panels, **view):
    configs = {p["id"]: p for p in panels}
    return {"name": "doc", "view": {"v": 1, **view, "layout": {"v": 1, "hierarchy": [{"type": "tile", "id": k} for k in configs], "controlState": {}, "panelConfigs": configs}}}


TABLE = {"id": T, "title": "Table 1", "columns": [column("obs", "population")], **rows_where("population", "obs_population_main", "=", "string", "group_b")}
BY_TABLE = {"source": {"type": "table", "key": T}}
GROUPING = {"id": G, "title": "Grouping 1", "version": 1, "partitionings": [BY_TABLE]}
GROUPING_TWO = {**GROUPING, "partitionings": [BY_TABLE, source("population")]}
BY_GROUPING = {"source": {"type": "cell-group", "key": G}}
GENE_TABLE = {"id": V, "title": "Genes 1", "columns": [column("var", "set")], **rows_where("set", "var_set_main", "=", "string", "low")}
SIGNATURE = {"id": S, "title": "Set 1", "version": 1, "genes": GENES[:6], "down": [], "input": "X", "method": "zscore_mean"}
SETS = [BY_TABLE, {**source("batch"), "member": {"levels": ["c:run_1"]}}]


GROUP_SETS = [{**BY_GROUPING, "member": {"group": ["@in"], "groupWas": ["in Table 1"]}}, SETS[1]]


def count(mode, **more):
    return {"id": COUNT, "version": 1, "mode": mode, **SIZE, **more}


def cell_plot(**more):
    return {"id": CELLS, "title": "Cells", "x": {"type": "obsm", "key": "X_umap", "column": "0"}, "y": {"type": "obsm", "key": "X_umap", "column": "1"},
            "pointSize": 6, "pointOpacity": 1, **SIZE, **more}


def gene_plot(**more):
    return {"id": GENE, "title": "Genes", "x": {"type": "varm", "key": "loads", "column": "0"}, "y": {"type": "varm", "key": "loads", "column": "1"},
            "color": {"type": "none", "key": "", "column": ""}, "pointSize": 12, "pointOpacity": 1, **SIZE, **more}


def cell_gene(mode, **more):
    return {"id": DOTS, "version": 1, "mode": mode, "color": {"stat": "mean", "layer": "X"}, "size": {"stat": "fraction_of_cells", "layer": "X"}, **SIZE, **more}


def score_table(table_of, title):
    """Table T filtered by a score above 1.5, its only filter: it waits for the score."""
    return {"id": T, "title": "Table 1", "columns": [column("gene-score", table_of, label=title), column("obs", "population")],
            **rows_where(title, f"gene-score_{table_of}_main", ">", "num", "1.5")}


TABLE_2 = {"id": "cell-table-U", "title": "Table 2", "columns": [column("cell-group", G), column("obs", "batch")], **rows_where("batch", "obs_batch_main", "=", "string", "run_1")}
GROUPING_2 = {"id": "cell-grouping-H", "title": "Grouping 2", "version": 1, "partitionings": [{"source": {"type": "table", "key": "cell-table-U"}}, BY_TABLE]}

# --- the right numbers -------------------------------------------------------------------------------------------------------------------------

POP = OBS["population"].to_numpy().astype(str)
MEASURE, DEPTH = OBS["measure"].to_numpy(), OBS["depth"].to_numpy()
IN, OUT = "in Table 1", "not in Table 1"
MEMBER = np.where(IN_T, IN, OUT)


def z_score(genes):
    """The z-score mean of ``genes`` for each cell."""
    x = X.astype(np.float64)
    return ((x - x.mean(axis=0)) / x.std(axis=0))[:, genes].mean(axis=1)


def counts(labels):
    """{label: cells}."""
    names, n = np.unique(np.asarray(labels, dtype=str), return_counts=True)
    return {str(a): int(b) for a, b in zip(names, n)}


def _close(got, want, off, what):
    assert set(got) == set(want), f"{what}: the figure has {got}; the store has {want}"
    far = {k: (got[k], want[k]) for k in want if abs(got[k] - want[k]) > off}
    assert not far, f"{what}: (in the figure, in the store) {far}"


def bars_are(labels):
    def check(fig):
        _close({k[1]: v for k, v in fig.bars().items()}, counts(labels), 0.5, "cells of each bar")
    return check


def binned_bars_are(fig):
    """Bars of table T and two halves of the range of ``depth``; a bin's name is the page's, so each side of the table is compared by its numbers."""
    depth = DEPTH.astype(np.float32)
    high = depth >= (depth.min() + depth.max()) / 2
    got = {side: sorted(round(v) for k, v in fig.bars().items() if k[1].startswith(side + " |")) for side in (IN, OUT)}
    want = {side: sorted(int(n) for n in (((MEMBER == side) & high).sum(), ((MEMBER == side) & ~high).sum()) if n) for side in (IN, OUT)}
    assert got == want, f"cells of each bar: the figure has {got}, the store {want}"


def shares_are(fig):
    got = {k: v for k, v in fig.bars().items() if v > 1e-6}
    want = {(m, p): float((MEMBER[POP == p] == m).mean()) for p in GROUPS for m in (IN, OUT) if (MEMBER[POP == p] == m).any()}
    _close(got, want, 0.002, "share of each population")


def histogram_is(fig):
    edges = np.linspace(MEASURE.min(), MEASURE.max(), 9)
    middles = (edges[:-1] + edges[1:]) / 2
    got = {(g, int(np.abs(middles - x).argmin())): n for (g, x), n in fig.bars(numbers=True).items()}
    want = {(m, i): int(n) for m in (IN, OUT) for i, n in enumerate(np.histogram(MEASURE[MEMBER == m], edges)[0]) if n}
    _close(got, want, 0.6, "cells of each bin")


def slices_are(fig):
    _close(fig.slices(), {k: v / N for k, v in counts(MEMBER).items()}, 0.4 / N, "part of the circle")


FIELDS = {(p, m): int(((POP == p) & (MEMBER == m)).sum()) for p in GROUPS for m in (IN, OUT)}


def heatmap_is(fig):
    _close(fig.heat(), FIELDS, 3, "cells of each field")            # a colour tells apart numbers that are 1 to 3 of these 1,100 cells from each other


def heatmap_near(n):
    """The same plot with its colours spread over ``n`` - 10 to ``n`` + 10, so that a colour tells one cell; the other fields have the colour of an end."""
    def check(fig):
        assert n in FIELDS.values()
        _close(fig.heat(), {k: min(max(v, n - 10), n + 10) for k, v in FIELDS.items()}, 0.3, f"cells of each field, between {n - 10} and {n + 10}")
    return check


def density_at(x, y, keep):
    """The density of the cells ``keep`` at the places ``x``, ``y``: a Gaussian on every cell, as wide on each axis as Scott's rule says for ALL cells."""
    hx, hy = (v.std() * N ** (-1 / 6) for v in (MEASURE, DEPTH))
    out = [np.exp(-((a - MEASURE[keep]) / hx) ** 2 / 2 - ((b - DEPTH[keep]) / hy) ** 2 / 2).sum() for a, b in zip(x, y)]
    return np.array(out) / (2 * np.pi * hx * hy * keep.sum())


def densities_are(fig):
    """Every line of equal density lies where numpy has that density, for each group: the lines stand at 1/7 to 6/7 of the highest density.
    About 10 of the 2,400 cells in the wrong group move a line too far; ONE cell moves none that could be seen."""
    got = fig.peaks()
    assert set(got) == {IN, OUT}, f"a density for each of {IN} and {OUT}: the figure has {got}"
    want = (MEASURE[IN_T].mean(), DEPTH[IN_T].mean())        # the cells of table T are one round cloud: its densest place is its middle
    assert np.hypot(got[IN][0] - want[0], got[IN][1] - want[1]) < 0.5, f"the densest place of {IN}: the figure has {got[IN]}, the store {want}"
    x, y = (v.ravel() for v in np.meshgrid(np.linspace(MEASURE.min(), MEASURE.max(), 60), np.linspace(DEPTH.min(), DEPTH.max(), 60)))
    highest = {side: density_at(x, y, MEMBER == side) for side in (IN, OUT)}
    top = max(d.max() for d in highest.values())
    drawn = {IN: set(), OUT: set()}
    for side, at_x, at_y in fig.isolines():
        level = density_at(at_x, at_y, MEMBER == side) / top * 7
        nearest = round(float(np.median(level)))
        drawn[side].add(nearest)
        assert np.abs(level - nearest).max() < 0.05, f"a line of equal density of {side} runs through {level.min():.2f} to {level.max():.2f} sevenths of the highest density of the store"
    levels = {side: set(range(1, min(6, int(d.max() / top * 7)) + 1)) for side, d in highest.items()}
    assert drawn == levels, f"the lines of equal density, in sevenths of the highest: the figure has {drawn}, the store {levels}"


def points_of(labels):
    def check(fig):
        assert fig.pictures(), "the cell points asked for are not in the figure"
        got = fig.groups_at(MEASURE, DEPTH)
        assert (got != None).mean() > 0.99, f"{(got == None).sum()} of {N} cell points are missing"    # noqa: E711
        off = (got != labels).sum()                       # two points that lie over each other, or one at the very edge
        assert off <= 3, f"{off} of {N} cell points have another group: the figure has {counts(got)}, the store {counts(labels)}"
    return check


def both(*checks):
    def check(fig):
        for one in checks:
            one(fig)
    return check


def regions():
    """(only T, only run_1, both, none)."""
    return tuple(int(x.sum()) for x in (IN_T & ~RUN_1, RUN_1 & ~IN_T, IN_T & RUN_1, ~IN_T & ~RUN_1))


def subset_bars_are(n):
    """Bars over ``n`` cells drawn from the store: which cells is the server's choice, how many and in which groups they can be is not."""
    def check(fig):
        got = {k[1]: v for k, v in fig.bars().items()}
        assert set(got) == set(counts(PAIRS)), f"the groups: the figure has {got}, the store {counts(PAIRS)}"
        assert abs(sum(got.values()) - n) < 1, f"{sum(got.values()):.1f} cells are drawn, {n} are shown"
    return check


def venn_is(first=rf"A \u00b7 {IN} \({IN_T.sum():,}\)"):
    """The counts by their PLACE: in the first circle alone, in the second alone, in both; and which circle is whose. ``first``: the first set's label, a pattern."""
    def check(fig):
        only_t, only_run, inner, none = regions()
        at, names = fig.venn()
        assert set(names) == {0, 1} and re.fullmatch(first, names[0]) and names[1] == f"B \u00b7 batch is run_1 ({RUN_1.sum():,})", f"the names beside the circles: {names}"
        want = {frozenset({0}): only_t, frozenset({1}): only_run, frozenset({0, 1}): inner}
        assert at == {k: f"{n:,}{n / N:.3f}" for k, n in want.items()}, f"the regions by their place: the figure has {at}, the store {want}"
        assert f"{none:,} cells in no set" in fig.texts(), f"the cells in no set: the figure has {fig.texts()}, the store {none}"
    return check


def upset_is(first=IN):
    """The number over each bar by the DOTS under it, and the size of each set. ``first``: the first set's name."""
    def check(fig):
        only_t, only_run, inner, _ = regions()
        want = {frozenset({first}): only_t, frozenset({"batch is run_1"}): only_run, frozenset({first, "batch is run_1"}): inner}
        got = fig.upset()
        assert got == {k: f"{n:,}" for k, n in want.items()}, f"the bars by the dots under them: the figure has {got}, the store {want}"
        assert {f"{IN_T.sum():,}", f"{RUN_1.sum():,}"} <= set(fig.texts()), f"the sizes of the sets are not in {fig.texts()}"
    return check


def cells_are(labels):
    """The group of every cell as its colour says it; ``None`` for a cell that is drawn in no group's colour. One cell may be the
    focused one, which wears a mark in another colour; a table that was not read yet moves hundreds."""
    def check(fig):
        got = fig.groups_at(*UMAP.T)
        off = [(i, got[i], labels[i]) for i in range(N) if got[i] != labels[i]]
        assert len(off) <= 1, f"{len(off)} of {N} cells have another group: by colour {counts(got)}, in the store {counts(labels)}"
    return check


def coloured_by(values, at=UMAP):
    """Every point's colour is its value on the colour bar (but for the mark of one focused point)."""
    def check(fig):
        colour, opacity = fig.points(*at.T)
        assert (opacity > 0.5).all(), f"{(opacity <= 0.5).sum()} points are missing"
        got, _ = fig.values_of(colour)
        off = np.abs(got - values) > 0.02 * np.ptp(values)
        assert off.sum() <= 1, f"{off.sum()} of {len(values)} points have another value; the first: {got[off][:5].round(2)}, in the store {np.asarray(values)[off][:5].round(2)}"
    return check


def genes_in_table(fig):
    """By the colours: the genes outside the table are drawn grey. The legend names the others only until the filter is edited, so it is not asked."""
    colour, opacity = fig.points(*LOADS.T)
    assert (opacity > 0.2).all(), f"{(opacity <= 0.2).sum()} genes are not drawn"
    drawn = np.ptp(colour, axis=1) > 40
    assert (drawn == IN_V).all(), f"genes in the table: the figure has {np.flatnonzero(drawn).tolist()}, the store {np.flatnonzero(IN_V).tolist()}"


def means_are(groups, genes, names=None, dots=False):
    """A Cell-Gene Plot: the mean of each gene (a column) in each group (a row), by the colour of its field or dot."""
    def check(fig):
        want = {((names or GENES)[g], k): float(X[groups == k][:, genes[i] if names else g].mean()) for i, g in enumerate(range(len(names)) if names else genes) for k in np.unique(groups)}
        _close(fig.dots() if dots else fig.heat(), want, 0.05, "mean of each gene in each group")
        if dots:                                             # a dot's radius is a straight line in the part of the cells that have the gene
            radius = fig.radii()
            part = {(GENES[g], k): float((X[groups == k][:, g] > 0).mean()) for g in genes for k in np.unique(groups)}
            assert set(radius) == set(part), f"the dots: the figure has {sorted(radius)}, the store {sorted(part)}"
            x, y = np.array([part[k] for k in part]), np.array([radius[k] for k in part])
            slope, start = np.polyfit(x, y, 1)
            off = np.abs(slope * x + start - y).max()        # pixels; one cell more in a group is 0.05 or more
            assert slope > 0, f"the dots get smaller the more cells have the gene: {slope:.1f} pixels from none to all"
            assert off < 0.02, f"the dots' sizes are not the parts of cells in the store: {off:.2f} pixels off"
            says = [(number, (r - start) / slope) for r, number in fig.size_legend()]
            assert len(says) > 1 and all(abs(a - b) < 0.01 for a, b in says), f"the legend of the sizes: (its number, the part of cells such a dot stands for) {says}"
    return check


PAIRS = np.array([f"{m} | {p}" for m, p in zip(MEMBER, POP)])
SCORED = z_score(IN_V) > 1.5
CHAIN = np.array([f"{'in' if r else 'not in'} Table 2 | {m}" for r, m in zip(RUN_1, MEMBER)])
RUNS = OBS["batch"].to_numpy().astype(str)
ONLY = lambda keep: np.where(keep, RUNS, None)                               # noqa: E731
BY = {"cellAxis": {"type": "cell-group", "key": G}, "sections": [{"source": S, "rows": "genes"}]}

#: name -> (the panel set, the panel to export, what its figure must hold)
CASES = {
    "count-bar": (panel_set(TABLE, GROUPING_TWO, count("bar", x=BY_GROUPING)), COUNT, bars_are(PAIRS)),
    "count-bar-table": (panel_set(TABLE, count("bar", x=BY_TABLE)), COUNT, bars_are(MEMBER)),
    "count-share": (panel_set(TABLE, GROUPING, count("bar", x=source("population"), split=BY_GROUPING, value={"kind": "share", "of": "x"})), COUNT, shares_are),
    "count-hist": (panel_set(TABLE, GROUPING, count("histogram", x=source("measure", method="equal_width", bins=8), split=BY_GROUPING)), COUNT, histogram_is),
    "count-pie": (panel_set(TABLE, GROUPING, count("pie", x=BY_GROUPING)), COUNT, slices_are),
    "count-heatmap": (panel_set(TABLE, GROUPING, count("heatmap", x=source("population"), y=BY_GROUPING)), COUNT, heatmap_is),
    **{f"count-heatmap-near-{n}": (panel_set(TABLE, GROUPING, count("heatmap", x=source("population"), y=BY_GROUPING, color={"min": n - 10, "max": n + 10})), COUNT, heatmap_near(n))
       for n in (0, 500, 800, 1100)},
    "count-density2d": (panel_set(TABLE, GROUPING, count("density2d", x=source("measure"), y=source("depth"), split=BY_GROUPING)), COUNT, densities_are),
    "count-density2d-points": (panel_set(TABLE, GROUPING, count("density2d", x=source("measure"), y=source("depth"), split=BY_GROUPING, layers={"points": True})),
                               COUNT, points_of(MEMBER)),
    "count-density2d-points-only": (panel_set(count("density2d", x=source("measure"), y=source("depth"), split=source("population"), layers={"points": True})),
                                    COUNT, points_of(POP)),
    "venn": (panel_set(TABLE, count("venn", sets=SETS)), COUNT, venn_is()),
    "upset": (panel_set(TABLE, count("upset", sets=SETS)), COUNT, upset_is()),
    "venn-of-a-group": (panel_set(TABLE, GROUPING, count("venn", sets=GROUP_SETS)), COUNT, venn_is(rf"A \u00b7 Grouping 1: in Tabl.* \({IN_T.sum():,}\)")),
    "upset-of-a-group": (panel_set(TABLE, GROUPING, count("upset", sets=GROUP_SETS)), COUNT, upset_is(f"Grouping 1: {IN}")),
    "count-bar-subset": (panel_set(TABLE, GROUPING_TWO, count("bar", x=BY_GROUPING), subset={"n": 1200, "seed": 7}), COUNT, subset_bars_are(1200)),
    "cell-grouping": (panel_set(TABLE, GROUPING_TWO, cell_plot(color=column("cell-group", G))), CELLS, cells_are(PAIRS)),
    "cell-table-colour": (panel_set(TABLE, cell_plot(color=column("table", T))), CELLS, cells_are(MEMBER)),
    "cell-mask": (panel_set(TABLE, cell_plot(color=column("obs", "batch"), tableFilter=T)), CELLS, cells_are(ONLY(IN_T))),
    "cell-mask-removed": (panel_set(TABLE, cell_plot(color=column("obs", "batch"), tableFilter=T, removeNonTableEntries=True)), CELLS, cells_are(ONLY(IN_T))),
    "cell-score": (panel_set(SIGNATURE, cell_plot(color=column("gene-score", S, label="Set 1"))), CELLS, coloured_by(z_score(IN_V))),
    "cell-score-of-gene-table": (panel_set(GENE_TABLE, cell_plot(color=column("gene-score", V, label="Genes 1"))), CELLS, coloured_by(z_score(IN_V))),
    "cell-plain": (panel_set(cell_plot(color=column("obs", "population"))), CELLS, cells_are(POP)),
    "gene-mask": (panel_set(GENE_TABLE, gene_plot(tableFilter=V)), GENE, genes_in_table),
    "gene-group-stat": (panel_set(TABLE, GROUPING, gene_plot(color={"type": "group-stat", "key": G, "column": '["@in"]', "stat": "mean", "layer": "X", "groupWas": [IN]})),
                        GENE, coloured_by(X[IN_T].mean(axis=0), LOADS)),
    "gene-table-stat": (panel_set(TABLE, gene_plot(color={"type": "table-stat", "key": T, "stat": "mean", "layer": "X"})), GENE, coloured_by(X[IN_T].mean(axis=0), LOADS)),
    "cellgene-heatmap": (panel_set(TABLE, GROUPING_TWO, SIGNATURE, cell_gene("heatmap", **BY)), DOTS, means_are(PAIRS, range(6))),
    "cellgene-dots": (panel_set(TABLE, GROUPING_TWO, SIGNATURE, cell_gene("dots", **BY)), DOTS, means_are(PAIRS, range(6), dots=True)),
    "cellgene-genes-of-table": (panel_set(GENE_TABLE, cell_gene("heatmap", cellAxis=column("obs", "population"), sections=[{"source": V, "rows": "genes"}])),
                                DOTS, means_are(POP, range(6))),
    "cellgene-set-row": (panel_set(GENE_TABLE, cell_gene("heatmap", cellAxis=column("obs", "population"), sections=[{"source": V, "rows": "set"}])),
                         DOTS, means_are(POP, [IN_V], ["Genes 1"])),
    "chain-score-table-grouping-count": (panel_set(SIGNATURE, score_table(S, "Set 1"), GROUPING_TWO, count("bar", x=BY_GROUPING)), COUNT,
                                         bars_are([f"{IN if s else OUT} | {p}" for s, p in zip(SCORED, POP)])),
    "chain-two-tables-count": (panel_set(TABLE, GROUPING, TABLE_2, GROUPING_2, count("bar", x={"source": {"type": "cell-group", "key": "cell-grouping-H"}})),
                               COUNT, bars_are(CHAIN)),
    "chain-gene-table-score-table-mask": (panel_set(GENE_TABLE, score_table(V, "Genes 1"), cell_plot(color=column("obs", "batch"), tableFilter=T)), CELLS, cells_are(ONLY(SCORED))),
}

#: the one that needs the wide store: a grouping whose update is over the default limit by the server's own estimate
SLOW = {"count-bar-slow": (panel_set(TABLE, {**GROUPING, "partitionings": [BY_TABLE, {"source": {"type": "obsm", "key": "X_wide", "column": "0"}, "binning": {"method": "equal_width", "bins": 2}}]},
                                     count("bar", x=BY_GROUPING)), COUNT, binned_bars_are)}
