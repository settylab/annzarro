""""Save plain Python" of a Cell Count Plot, bars, histogram and heatmap: the file runs, and its counts are the data's own.

The reference for a histogram is ``annzarro.core.binning``, which makes the page's bins. The file is run in a process of its own, its
legend behaving as matplotlib's before 3.10; its counts, edges and labels are read back.
"""
import json
import os
import subprocess
import sys
from fractions import Fraction

import numpy as np
import pytest

pytest.importorskip("matplotlib", reason="the file that is written draws with matplotlib (the test extra carries it)")
anndata = pytest.importorskip("anndata")

import pandas as pd  # noqa: E402
from scipy import sparse  # noqa: E402

from annzarro.core import binning, subset  # noqa: E402
from annzarro.tests.server.test_plain_python import HOSTILE, served  # noqa: E402,F401

CELLS, COLUMN, SPLIT, NUMBER = 300, 'col "x" # $a_{$', "'''\"\"\"; import os", "n$_{$ \" counts"
PID = "cell-count-1"
NAMES = [*HOSTILE, None]
BATCHES = ["_under", "b1", 'b"2']
RUNNER = r'''
import json, runpy, sys
import numpy as np
from matplotlib.axes import Axes
from matplotlib.figure import Figure
def old(legend):                       # matplotlib before 3.10 leaves out a label that begins with "_"
    def made(self, handles, labels, *a, **k):
        kept = [(h, l) for h, l in zip(handles, labels) if not str(l).startswith("_")]
        return legend(self, [h for h, _ in kept], [l for _, l in kept], *a, **k)
    return made
Axes.legend, Figure.legend = old(Axes.legend), old(Figure.legend)
save, figures = Figure.savefig, []
def keep(self, *a, **k):
    save(self, *a, **k)
    figures.append(self)
Figure.savefig = keep
import contextlib, io
printed = io.StringIO()
with contextlib.redirect_stdout(printed):
    g = runpy.run_path(sys.argv[1], run_name="__main__")
ax = figures[0].axes[0]
found = ax.get_legend()
def plain(a):
    return None if a is None else np.asarray(a, dtype=float).tolist()
json.dump({"printed": printed.getvalue(), "range": plain([g.get("low", np.nan), g.get("high", np.nan)]), "count": plain(g["count"]), "written": np.asarray(g["text"]).tolist() if "text" in g else None, "value": plain(g["value"]), "edges": plain(g.get("edges")),
           "x": [t.label1.get_text() for t in ax.xaxis.get_major_ticks() if t.label1.get_visible()],
           "y": [t.label1.get_text() for t in ax.yaxis.get_major_ticks() if t.label1.get_visible()],
           "title": ax.get_title(), "titles": [ax.get_xlabel(), ax.get_ylabel()], "texts": [t.get_text() for t in ax.texts],
           "legend": [] if found is None else [[t.get_text(), "#%02x%02x%02x" % tuple(round(255 * float(q)) for q in np.ravel(h.get_facecolor())[:3])]
                                               for t, h in zip(found.get_texts(), getattr(found, "legend_handles", None) or found.legendHandles)]},
          open("figure.json", "w"))
'''


def made(folder, name, zarr_format=2, empty=()):
    """`empty`: levels of both columns that the data names and no cell has."""
    rng = np.random.default_rng(5)
    numbers = np.round(rng.gamma(2.0, 6.0, CELLS), 1)
    numbers[::29], numbers[1], numbers[2] = np.nan, np.inf, -np.inf
    obs = pd.DataFrame({COLUMN: pd.Categorical([NAMES[i % len(NAMES)] for i in range(CELLS)], categories=[*HOSTILE, *empty]),
                        SPLIT: pd.Categorical([BATCHES[v] for v in rng.choice(3, CELLS, p=[0.5, 0.3, 0.2])], categories=[*BATCHES, *empty]),
                        NUMBER: numbers, "whole": rng.integers(0, 40, CELLS)}, index=[f"c{i}" for i in range(CELLS)])
    data = anndata.AnnData(X=sparse.csr_matrix((CELLS, 2), dtype="float32"), obs=obs)
    path = folder / name
    if name.endswith(".h5ad"):
        data.write_h5ad(path)
    else:
        with anndata.settings.override(zarr_write_format=zarr_format):
            data.write_zarr(path)
    return path, obs


def levels(names, label="no value", colors=False):
    return [{"value": n, "label": label if n is None else n, **({"color": f"#1122{i:02x}"} if colors else {})} for i, n in enumerate(names)]


def drawn(mode="bar", split=False, **more):
    facts = {"kind": "counts", "mode": mode, "width": 700, "height": 500, "scale": 1, "value": "count", "base": "all", "labels": "none",
             "xTitle": 'x $title$ "', "yTitle": "Cells\n'''", "legend": split, "legendTitle": SPLIT, "arrangement": "stack", "horizontal": False,
             "log": False, "reverse": False, "color": "#445566", "split": levels(BATCHES, colors=True) if split else None,
             "x": levels(NAMES), "told": ["shown"]}
    if mode == "heatmap":
        facts.update(y=levels(BATCHES), stops=[[0, "#000000"], [1, "#ff0000"]], min=None, max=None, center=None, barTitle="Cells <b>")
    return {**facts, **more}


def view(x=COLUMN, subset_spec=None, **more):
    config = {"x": {"source": {"type": "obs", "key": x}}, "split": {"source": {"type": "obs", "key": SPLIT}},
              "y": {"source": {"type": "obs", "key": SPLIT}}, **more}
    return {"v": 1, "constants": {}, "subset": subset_spec, "layout": {"panelConfigs": {PID: config}}}


def ask(client, path, v, d):
    return client.post("/api/v1/export/plain-python", query_string={"dataset_path": path.name}, json={"view": v, "panel": PID, "drawn": d})


def script_of(client, path, v, d):
    reply = ask(client, path, v, d)
    assert reply.status_code == 200, reply.get_json()
    return reply.get_json()["script"]


def run(script, folder, code=0):
    folder.mkdir(exist_ok=True)
    (folder / "plot.py").write_text(script, encoding="ascii")
    (folder / "runner.py").write_text(RUNNER, encoding="ascii")
    env = dict(os.environ, MPLBACKEND="Agg", MPLCONFIGDIR=str(folder / "mpl"))
    done = subprocess.run([sys.executable, "runner.py", "plot.py"], cwd=folder, env=env, capture_output=True, text=True, encoding="utf-8", timeout=300)
    assert done.returncode == code, done.stdout + done.stderr
    if code:
        return done.stderr
    assert (folder / f"{PID}.png").stat().st_size > 1000
    return json.loads((folder / "figure.json").read_text()), done.stderr


def table(a, b, rows=None):
    """Cells per (level of ``a``, level of ``b``), counted here."""
    out = np.zeros((len(a[1]), len(b[1])))
    for i, x in enumerate(a[1]):
        for j, y in enumerate(b[1]):
            here = (a[0].isna() if x is None else a[0] == x) & (b[0].isna() if y is None else b[0] == y)
            out[i, j] = (here if rows is None else here.iloc[rows]).sum()
    return out


@pytest.mark.parametrize("name,fmt", [("a.zarr", 2), ("b.zarr", 3), ("c.h5ad", 0)])
def test_bars_and_tiles_hold_the_counts_of_the_data(served, tmp_path, name, fmt):
    folder, client = served
    path, obs = made(folder, name, fmt)
    want = table((obs[COLUMN].astype(object), NAMES), (obs[SPLIT].astype(object), BATCHES))
    for number, (d, value) in enumerate((
            (drawn(split=True), want),
            (drawn(), want.sum(axis=1, keepdims=True)),
            (drawn(split=True, value="share", base="x", labels="share"), want / want.sum(axis=1, keepdims=True)),
            (drawn(split=True, value="share", base="split", arrangement="dodge"), want / want.sum(axis=0, keepdims=True)),
            (drawn(split=True, value="share", base="all", arrangement="overlay", horizontal=True, labels="percent"), want / want.sum()),
            (drawn(split=True, arrangement="fill", log=False), want / want.sum(axis=1, keepdims=True)),
            (drawn(split=False, log=True, labels="count"), want.sum(axis=1, keepdims=True)),
            (drawn("heatmap", labels="count"), want),
            (drawn("heatmap", value="share", base="row", labels="share"), want / want.sum(axis=0, keepdims=True)),
            (drawn("heatmap", value="share", base="column", min=0.1, center=0.3), want / want.sum(axis=1, keepdims=True)))):
        figure, said = run(script_of(client, path, view(), d), tmp_path / str(number))
        assert "Warning" not in said, f"figure {number}: {said}"
        np.testing.assert_allclose(figure["value"], value, err_msg=str(number))


def written(n, base, how):
    """What a bar or tile of ``n`` of ``base`` cells says, by whole numbers alone."""
    if how == "count":
        return f"{n:,}"
    if not base:
        return ""
    if how == "share":
        return f"{float(round(Fraction(n, base), 3)):.3f}".rstrip("0").rstrip(".") if n else "0"
    return "0%" if not n else "<0.1%" if Fraction(n, base) < Fraction(1, 2000) else f"{float(round(Fraction(100 * n, base), 1)):.1f}%".replace(".0%", "%")


@pytest.mark.parametrize("how", ["count", "share", "percent"])
@pytest.mark.parametrize("mode", ["bar", "heatmap"])
def test_a_bar_or_tile_says_its_own_number(served, tmp_path, mode, how):
    """Every label against the cells counted here, a level without a cell on both axes among them; and none is written
    inside a numpy call that asks the processor afterwards whether something was invalid: it can say so of plain counts."""
    folder, client = served
    path, obs = made(folder, "a.zarr", empty=["nobody"])
    x, y = [*NAMES, "nobody"], [*BATCHES, "nobody"]
    want = table((obs[COLUMN].astype(object), x), (obs[SPLIT].astype(object), y)).astype(int)
    d = drawn(mode, split=mode == "bar", value="share", base="x" if mode == "bar" else "column", labels=how)
    d.update(x=levels(x), **({"split": levels(y, colors=True)} if mode == "bar" else {"y": levels(y)}))
    script = script_of(client, path, view(), d)
    figure, said = run(script, tmp_path / "run")
    assert "Warning" not in said, said
    assert figure["written"] == [[written(int(n), int(row.sum()), how) for n in row] for row in want]
    assert "vectorize" not in script


RECIPES = [{"method": "equal_width", "bins": 17}, {"method": "equal_count", "bins": 9}, {"method": "equal_count", "bins": 40},
           {"method": "manual", "thresholds": [5.0, 10.0, 20.5]}, {"method": "equal_width", "bins": 12, "range": [5, 30]},
           {"method": "equal_width", "bins": 12, "range": [5, 30], "outside": "clamp"}]


@pytest.mark.parametrize("column", [NUMBER, "whole"])
@pytest.mark.parametrize("recipe", RECIPES, ids=["width", "count", "count-tied", "manual", "range", "clamp"])
def test_a_histograms_bins_are_the_pages(served, tmp_path, recipe, column):
    folder, client = served
    path, obs = made(folder, "h.zarr")
    values = obs[column].to_numpy(dtype=float)
    raw = {"outside": "exclude", **recipe}
    recipe_ = binning.parse(raw, numeric=True, max_bins=2000, edges_default="shown")
    edges = binning.edges(lambda: [values], recipe_)
    codes = binning.assign(values, edges)
    want = np.array([(codes == k).sum() for k in range(len(binning.level_ids(edges)))])
    bins = {"method": raw["method"], "n": edges.n_bins if raw["method"] == "equal_width" else raw.get("bins", 50),
            "thresholds": raw.get("thresholds"), "range": raw.get("range"), "outside": raw["outside"], "from": "shown"}
    d = drawn("histogram", bins=bins, even=raw["method"] != "equal_width")
    figure, said = run(script_of(client, path, view(column), d), tmp_path / "run")
    assert "Warning" not in said, said
    np.testing.assert_allclose(figure["edges"], edges.edges)
    np.testing.assert_array_equal(np.ravel(figure["count"]), want)


def test_every_name_stands_where_it_belongs_and_does_nothing(served, tmp_path):
    folder, client = served
    path, obs = made(folder, "n.zarr")
    figure, _ = run(script_of(client, path, view(), drawn(split=True)), tmp_path / "run")
    assert figure["x"] == [*HOSTILE, "no value"] and figure["titles"] == ['x $title$ "', "Cells\n'''"]
    # listed from the top of a stack down, which is the groups' order; a name matplotlib would leave out stays
    assert figure["legend"] == [[name, f"#1122{i:02x}"] for i, name in enumerate(BATCHES)]


def test_a_sample_is_the_same_cells_the_server_shows(served, tmp_path):
    folder, client = served
    path, obs = made(folder, "s.zarr")
    spec = {"n": 90, "seed": 4}
    reply = ask(client, path, view(subset_spec=spec), drawn(split=True))
    assert reply.get_json()["note"] == "The figure shows a sample of 90 of 300 cells; the script takes the same ones."
    figure, said = run(reply.get_json()["script"], tmp_path / "run")
    rows, _info = subset.select_indices(CELLS, subset.parse_spec(json.dumps(spec)), lambda name: None)
    np.testing.assert_allclose(figure["value"], table((obs[COLUMN].astype(object), NAMES), (obs[SPLIT].astype(object), BATCHES), rows))


def test_data_that_changed_draws_and_says_what_changed(served, tmp_path):
    folder, client = served
    path, obs = made(folder, "u.zarr")
    script = script_of(client, path, view(), drawn(split=True))
    data = anndata.read_zarr(path)
    kept = data[data.obs[SPLIT] != "b1"].copy()
    kept.obs[SPLIT] = kept.obs[SPLIT].cat.remove_unused_categories()
    with anndata.settings.override(zarr_write_format=2):
        kept.write_zarr(folder / "changed.zarr")
    figure, said = run(script.replace(str(path), str(folder / "changed.zarr")), tmp_path / "run")
    assert [name for name, _ in figure["legend"]] == ["_under", 'b"2']
    assert "when this was written" in said, said
    del data.obs[SPLIT]
    with anndata.settings.override(zarr_write_format=2):
        data.write_zarr(folder / "bare.zarr")
    assert "no cell column" in run(script.replace(str(path), str(folder / "bare.zarr")), tmp_path / "bare", code=1)


@pytest.mark.parametrize("change,reason", [
    (lambda v, d: d.update(mode="pie"), "only bars"),
    (lambda v, d: d.update(told=[]), "beside the buttons"),
    (lambda v, d: v["layout"]["panelConfigs"][PID]["x"].update(source={"type": "cell-grouping", "key": "g"}), "not a cell column"),
    (lambda v, d: v["layout"]["panelConfigs"][PID]["x"]["source"].update(key="nowhere"), "not one the file can read"),
    (lambda v, d: d.update(x=levels([f"g{i}" for i in range(101)])), "more than 100"),
    (lambda v, d: d.update(labels="measure"), "statistic"),
])
def test_what_the_file_cannot_draw_is_said_and_nothing_is_written(served, change, reason):
    folder, client = served
    path, _ = made(folder, "r.zarr")
    v, d = view(), drawn()
    change(v, d)
    reply = ask(client, path, v, d)
    assert reply.status_code == 422 and reason in reply.get_json()["error"], reply.get_json()
    assert "script" not in reply.get_json()


def test_the_title_stands_and_bare_axes_stay_bare(served, tmp_path):
    folder, client = served
    path, _ = made(folder, "t.zarr")
    figure, _ = run(script_of(client, path, view(), drawn(title='A "title" $', bare=True)), tmp_path / "bare")
    assert figure["title"] == 'A "title" $' and figure["x"] == [] and figure["y"] == []
    figure, _ = run(script_of(client, path, view(), drawn("heatmap", title="t", bare=True)), tmp_path / "tiles")
    assert figure["title"] == "t" and figure["x"] == [] and figure["y"] == []


def test_a_zoomed_plot_is_refused(served):
    folder, client = served
    path, _ = made(folder, "z.zarr")
    reply = ask(client, path, view(viewport2D={"axes": "k", "xrange": [0, 1], "yrange": [0, 1]}), drawn())
    assert reply.status_code == 422 and "zoomed" in reply.get_json()["error"], reply.get_json()


GATHERED = {"value": None, "rest": True, "label": "a other", "color": "#777777"}


@pytest.mark.parametrize("mode", ["bar", "split", "heatmap"])
def test_other_is_every_value_but_the_named_ones_and_names_none_of_them(served, tmp_path, mode):
    folder, client = served
    names = ["kept", "hidden-one", "hidden-two", None]
    x = [names[i % 4] for i in range(80)]
    obs = pd.DataFrame({COLUMN: pd.Categorical(x, categories=names[:3]), SPLIT: pd.Categorical(["u", "v"] * 40)}, index=[f"c{i}" for i in range(80)])
    path = folder / "o.zarr"
    with anndata.settings.override(zarr_write_format=2):
        anndata.AnnData(X=np.zeros((80, 1), dtype="float32"), obs=obs).write_zarr(path)
    drawn_x = [{"value": "kept", "label": "kept"}, GATHERED, {"value": None, "label": "no value"}]
    two = [{"value": "u", "label": "u", "color": "#111111"}, {"value": "v", "label": "v", "color": "#222222"}]
    d = {"bar": drawn(x=drawn_x), "split": {**drawn(split=True, x=drawn_x), "split": two}, "heatmap": drawn("heatmap", x=drawn_x, y=two)}[mode]
    script = script_of(client, path, view(), d)
    assert "hidden" not in script
    figure, said = run(script, tmp_path / "run")
    want = np.array([[10, 10], [20, 20], [10, 10]]) if mode != "bar" else np.array([[20], [40], [20]])
    is_u = np.array([i % 2 == 0 for i in range(80)])
    if mode != "bar":
        want = np.array([[sum(1 for i in range(80) if (x[i] in group) and is_u[i] == u) for u in (True, False)]
                         for group in ({"kept"}, {"hidden-one", "hidden-two"}, {None})])
    np.testing.assert_allclose(figure["count"], want)
    assert figure["x"] == ["kept", "a other", "no value"] and "Warning" not in said, said
    assert "gathers 2 values" in figure["printed"], figure["printed"]


def test_a_value_new_to_the_data_is_counted_in_other_and_said(served, tmp_path):
    folder, client = served
    path, obs = made(folder, "o2.zarr")
    d = drawn(x=[{"value": NAMES[0], "label": "first"}, GATHERED])
    script = script_of(client, path, view(), d)
    data = anndata.read_zarr(path)
    data.obs[COLUMN] = data.obs[COLUMN].cat.add_categories(["brand new"])
    data.obs.loc[data.obs.index[:3], COLUMN] = "brand new"
    with anndata.settings.override(zarr_write_format=2):
        data.write_zarr(folder / "o3.zarr")
    figure, said = run(script.replace(str(path), str(folder / "o3.zarr")), tmp_path / "run")
    assert "counted in 'a other'" in said, said


@pytest.mark.parametrize("mode", ["bar", "split", "heatmap"])
def test_a_level_renamed_in_the_data_is_named_and_has_no_empty_bar(served, tmp_path, mode):
    folder, client = served
    path, obs = made(folder, "n1.zarr")
    two = [{"value": b, "label": b, "color": f"#1122{i:02x}"} for i, b in enumerate(BATCHES)]
    d = {"bar": drawn(), "split": drawn(split=True), "heatmap": drawn("heatmap", y=two)}[mode]
    script = script_of(client, path, view(), d)
    data = anndata.read_zarr(path)
    renamed_x, renamed_b = HOSTILE[1], BATCHES[1]
    data.obs[COLUMN] = data.obs[COLUMN].cat.rename_categories({renamed_x: "renamed one"})
    if mode != "bar":
        data.obs[SPLIT] = data.obs[SPLIT].cat.rename_categories({renamed_b: "renamed batch"})
    with anndata.settings.override(zarr_write_format=2):
        data.write_zarr(folder / "n2.zarr")
    figure, said = run(script.replace(str(path), str(folder / "n2.zarr")), tmp_path / "run")
    assert repr([renamed_x]) in said and "at least 1" in said, said
    assert renamed_x not in figure["x"] and len(figure["x"]) == len(NAMES) - 1, figure["x"]
    want = table((obs[COLUMN].astype(object), NAMES), (obs[SPLIT].astype(object), BATCHES))
    want = np.delete(want, 1, axis=0)
    if mode == "bar":
        want = want.sum(axis=1, keepdims=True)
    else:
        assert repr([renamed_b]) in said, said
        want = np.delete(want, 1, axis=1)
    np.testing.assert_allclose(figure["count"], want)


def test_a_column_of_whole_numbers_that_did_not_change_says_nothing(served, tmp_path):
    folder, client = served
    path, _ = made(folder, "n3.zarr")
    d = drawn(x=[{"value": "1", "label": "1"}, GATHERED], had={"x": 40})
    _, said = run(script_of(client, path, view("whole"), d), tmp_path / "run")
    assert "Warning" not in said, said


@pytest.mark.parametrize("limit", [{"min": 500}, {"max": -5}])
def test_one_color_limit_past_every_value_takes_the_range_of_the_data(served, tmp_path, limit):
    folder, client = served
    path, obs = made(folder, "lim.zarr")
    two = [{"value": b, "label": b, "color": f"#1122{i:02x}"} for i, b in enumerate(BATCHES)]
    figure, _ = run(script_of(client, path, view(), drawn("heatmap", y=two, **limit)), tmp_path / "run")
    want = table((obs[COLUMN].astype(object), NAMES), (obs[SPLIT].astype(object), BATCHES))
    assert figure["range"] == [want.min(), want.max()], figure["range"]
