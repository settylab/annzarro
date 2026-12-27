""""Save plain Python" of a Cell-Gene Plot, dots and heatmap: the file runs, and its matrices are those of the page's statistics.

The reference is computed here from the data: the five moments of each group and gene, then ``annzarro.core.group_statistics``, which is
held to the browser's own functions. The file is run in a process of its own; its matrices and labels are read back.
"""
import json
import os
import subprocess
import sys

import numpy as np
import pytest

pytest.importorskip("matplotlib", reason="the file that is written draws with matplotlib (the test extra carries it)")
anndata = pytest.importorskip("anndata")

import pandas as pd  # noqa: E402
from scipy import sparse  # noqa: E402

from annzarro.core import group_statistics as gs  # noqa: E402
from annzarro.core import subset  # noqa: E402
from annzarro.tests.server.test_plain_python import HOSTILE, served  # noqa: E402,F401

CELLS, COLUMN = 200, 'col "x" # $a_{$'
GENES = ['g"); raise SystemExit(7)  # $x$', "two\nlines # not a comment", "'''\"\"\"; import os", "flat", "g4"]
PID = "cell-gene-1"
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
g = runpy.run_path(sys.argv[1], run_name="__main__")
ax = figures[0].axes[0]
def plain(a):
    return None if a is None else np.asarray(a, dtype=float).tolist()
json.dump({"range": plain([g.get("low", np.nan), g.get("high", np.nan)]), "span": plain([g.get("small", np.nan), g.get("big", np.nan)]), "color": plain(g["color"]), "size": plain(g.get("size")), "across": list(g["across"]), "down": list(g["down"]),
           "x": [t.get_text() for t in ax.get_xticklabels()], "y": [t.get_text() for t in ax.get_yticklabels()],
           "bold": [t.get_text() for t in ax.get_xticklabels() + ax.get_yticklabels() if t.get_fontweight() == "bold"],
           "dots": [len(c.get_offsets()) for c in ax.collections], "title": ax.get_title(),
           "legend": [[t.get_text(), "#%02x%02x%02x" % tuple(round(255 * q) for q in h.get_facecolor()[:3])]
                      for a in figures[0].axes[1:] if a.get_legend() and a.get_legend().get_title().get_text() == g.get("GROUP_TITLE")
                      for t, h in zip(a.get_legend().get_texts(), a.get_legend().legend_handles)]}, open("figure.json", "w"))
'''
NAMES = [*HOSTILE, None]


def made(folder, name, matrix="csr", zarr_format=2, names=NAMES):
    """A store with hostile group and gene names, a gene that is constant, and values that are missing or not finite."""
    rng = np.random.default_rng(3)
    group = [names[i % len(names)] for i in range(CELLS)]
    counts = rng.poisson(1.5, size=(CELLS, 5)).astype("float32")
    counts[:, 3] = 0.1
    values = counts.copy()
    if matrix == "dense":
        values[::7, 1], values[5, 2] = np.nan, np.inf
    data = anndata.AnnData(X={"csr": sparse.csr_matrix, "csc": sparse.csc_matrix, "dense": np.asarray}[matrix](values),
                           obs=pd.DataFrame({COLUMN: pd.Categorical(group, categories=[n for n in names if n is not None])},
                                            index=[f"c{i}" for i in range(CELLS)]),
                           var=pd.DataFrame(index=GENES))
    path = folder / name
    if name.endswith(".h5ad"):
        data.write_h5ad(path)
    else:
        with anndata.settings.override(zarr_write_format=zarr_format):
            data.write_zarr(path)
    return path, group, np.where(np.isfinite(values), values, np.nan).astype(float)


def stat(name, above=None, layer="X"):
    return {"stat": name, "layer": layer, "detectAbove": above, "title": f"{name} <of> $X$", "min": None, "max": None}


def drawn(color="mean", size="fraction_of_cells", scaling="none", names=NAMES, mode="dots", above=None, **more):
    order = [n for n in names if n is not None] + [None]
    return {"kind": "matrix", "mode": mode, "swap": False, "width": 700, "height": 500, "scale": 1, "title": "a $title$ \"'", "focused": GENES[0],
            "noValue": "rgba(150, 150, 150, 1.)", "genes": GENES,
            "groups": [{"name": "no value" if n is None else n, "value": n, "color": f"#1122{i:02x}"} for i, n in enumerate(order)],
            "color": {**stat(color, above), "scaling": scaling, "stops": [[0, "#000000"], [1, "#ff0000"]], "center": None, "printValues": False},
            "size": {**stat(size, above), "scale": 1, "largest": None, "smallest": 3} if size and mode == "dots" else None,
            "oneSize": not size, "outline": {"color": "#000000", "width": 1}, "opacity": 1, "colorBar": True, "sizeLegend": True,
            "strip": True, "stripLegend": True, "stripTitle": COLUMN, "legendOrder": list(range(len(order))),
            "geneLabels": True, "groupLabels": True, "told": ["shown"], **more}


def view(subset_spec=None, axis=None):
    config = {"cellAxis": axis or {"type": "obs", "key": COLUMN, "column": ""}}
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


def expected(values, group, statistic, scaling="none", above=None, names=NAMES):
    """Groups x genes, as the page's functions give it from the moments of the data."""
    order = [n for n in names if n is not None] + [None]
    members = [np.array([g == n for g in group]) for n in order]
    members = [m for m in members if m.any()]
    threshold = 0.0 if above is None else above
    moments = []
    for j in range(values.shape[1]):
        m = np.zeros((len(members), 5))
        for k, cells in enumerate(members):
            v = values[cells, j]
            v = v[np.isfinite(v)]
            m[k] = len(v), v.sum(), (v ** 2).sum(), (v > threshold).sum(), v[v > threshold].sum()
        moments.append(m)
    sizes = [int(c.sum()) for c in members]
    flat = np.concatenate([gs.statistic_column(statistic, m, len(members), sizes) for m in moments])
    references = [gs.pooled_reference(m) for m in moments]
    return gs.scale(flat, values.shape[1], len(members), scaling, references).reshape(values.shape[1], len(members)).T


def close(got, want):
    np.testing.assert_allclose(np.asarray(got, dtype=float), want, rtol=1e-6, atol=1e-7, equal_nan=True)


STORES = [("a.zarr", "csr", 2), ("b.zarr", "csc", 3), ("c.zarr", "dense", 2), ("d.h5ad", "csr", 0), ("e.h5ad", "dense", 0)]


@pytest.mark.parametrize("name,matrix,zarr_format", STORES)
def test_the_matrices_are_those_of_the_pages_statistics(served, tmp_path, name, matrix, zarr_format):
    folder, client = served
    path, group, values = made(folder, name, matrix, zarr_format)
    for number, (color, size, scaling, above) in enumerate((("mean", "fraction_of_cells", "none", None), ("sum", "count", "var", None),
                                                            ("sd", "mean_expressing", "group", 1), ("mean_vs_rest", "mean", "z_groups", None),
                                                            ("mean", "sd", "z_pooled", None), ("sd", "fraction_of_cells", "var", 0.5))):
        figure, said = run(script_of(client, path, view(), drawn(color, size, scaling, above=above)), tmp_path / str(number))
        assert "Warning" not in said, said
        close(figure["color"], expected(values, group, color, scaling, above))
        close(figure["size"], expected(values, group, size, above=above))


def test_every_name_stands_on_its_own_tick_and_does_nothing(served, tmp_path):
    folder, client = served
    path, group, values = made(folder, "n.zarr")
    script = script_of(client, path, view(), drawn())
    figure, said = run(script, tmp_path / "run")
    assert figure["x"] == GENES and figure["y"] == [*HOSTILE, "no value"]
    assert figure["bold"] == [GENES[0]] and figure["title"] == "a $title$ \"'"
    assert figure["dots"] == [len(GENES) * len(NAMES)]


def test_swapped_axes_swap_the_matrix_and_the_labels(served, tmp_path):
    folder, client = served
    path, group, values = made(folder, "s.zarr")
    figure, _ = run(script_of(client, path, view(), drawn(mode="heatmap", swap=True)), tmp_path / "run")
    close(figure["color"], expected(values, group, "mean").T)
    assert figure["x"] == [*HOSTILE, "no value"] and figure["y"] == GENES


def test_a_sample_is_the_same_cells_the_server_shows(served, tmp_path):
    folder, client = served
    path, group, values = made(folder, "t.zarr")
    spec = {"n": 60, "seed": 4}
    reply = ask(client, path, view(spec), drawn())
    assert reply.get_json()["note"] == "The figure shows a sample of 60 of 200 cells; the script takes the same ones."
    figure, said = run(reply.get_json()["script"], tmp_path / "run")
    assert "Warning" not in said, said
    rows, _info = subset.select_indices(CELLS, subset.parse_spec(json.dumps(spec)), lambda name: None)
    want = expected(values[rows], [group[i] for i in rows], "mean")
    # groups that have no cell in the sample are not rows: the file says so, and the others are the server's
    close(figure["color"], want)


def test_data_that_changed_draws_and_says_what_changed(served, tmp_path):
    folder, client = served
    path, group, values = made(folder, "u.zarr")
    script = script_of(client, path, view(), drawn())
    data = anndata.read_zarr(path)
    kept = data[data.obs[COLUMN] != "plain", data.var_names != "g4"].copy()
    kept.obs["x"] = 1
    with anndata.settings.override(zarr_write_format=2):
        kept.write_zarr(folder / "changed.zarr")
    figure, said = run(script.replace(str(path), str(folder / "changed.zarr")), tmp_path / "run")
    assert figure["x"] == GENES[:4] and "plain" not in figure["y"]
    for words in ("Genes the data does not have", "No cell of the group 'plain'", "when this was written"):
        assert words in said, said
    with anndata.settings.override(zarr_write_format=2):
        data[:, []].copy().write_zarr(folder / "bare.zarr")
    assert "none of the genes" in run(script.replace(str(path), str(folder / "bare.zarr")), tmp_path / "bare", code=1)


@pytest.mark.parametrize("change,reason", [
    (lambda v, d: d.update(mode="box"), "only dots and a heatmap"),
    (lambda v, d: v["layout"]["panelConfigs"][PID].update(cellAxis={"type": "cell-grouping", "key": "g"}), "Cell Grouping"),
    (lambda v, d: d["color"].update(stat="zscore_mean"), "its statistic"),
    (lambda v, d: d["size"].update(layer="nowhere"), "a matrix the file cannot read"),
    (lambda v, d: v["layout"]["panelConfigs"][PID]["cellAxis"].update(key="nowhere"), "the column of its groups"),
    (lambda v, d: d.update(genes=["g"] * 201), "more than 200 genes"),
])
def test_what_the_file_cannot_draw_is_said_and_nothing_is_written(served, change, reason):
    folder, client = served
    path, _, _ = made(folder, "r.zarr")
    v, d = view(), drawn()
    change(v, d)
    reply = ask(client, path, v, d)
    assert reply.status_code == 422 and reason in reply.get_json()["error"], reply.get_json()
    assert "script" not in reply.get_json()


@pytest.mark.parametrize("name,fmt", [("v.zarr", 2), ("v.h5ad", 0)])
def test_a_category_no_cell_has_is_no_change(served, tmp_path, name, fmt):
    folder, client = served
    path, _, _ = made(folder, name, zarr_format=fmt, names=["B cells", "T cells", None])
    data = anndata.read_h5ad(path) if fmt == 0 else anndata.read_zarr(path)
    data.obs[COLUMN] = data.obs[COLUMN].cat.add_categories(["nobody"])
    if fmt == 0:
        data.write_h5ad(path)
    else:
        with anndata.settings.override(zarr_write_format=fmt):
            data.write_zarr(folder / "w.zarr")
        path = folder / "w.zarr"
    figure, said = run(script_of(client, path, view(), drawn(names=["B cells", "T cells", None])), tmp_path / "run")
    assert "Warning" not in said, said


def test_no_name_of_what_the_plot_does_not_use_stands_in_the_file(served, tmp_path):
    folder, client = served
    path, group, values = made(folder, "q.zarr")
    d = drawn(focused="NotARowGene")
    d["legendOrder"] = [*d["legendOrder"], "a group not drawn", 99]
    script = script_of(client, path, view(), d)
    assert "NotARowGene" not in script and "a group not drawn" not in script
    figure, said = run(script, tmp_path / "run")
    assert figure["bold"] == [] and "Warning" not in said, said


def test_the_legend_holds_every_group_with_its_own_color(served, tmp_path):
    folder, client = served
    names = ["_under", "no value", "plain", None]       # a label matplotlib would leave out, and two groups that read alike
    path, _, _ = made(folder, "l.zarr", names=names)
    d = drawn(names=names)
    d["legendOrder"] = [2, 0, 1, 3]
    figure, said = run(script_of(client, path, view(), d), tmp_path / "run")
    assert figure["legend"] == [["plain", "#112202"], ["_under", "#112200"], ["no value", "#112201"], ["no value", "#112203"]]


def test_no_file_holds_names_the_line_beside_the_buttons_did_not_say(served):
    folder, client = served
    path, _, _ = made(folder, "told.zarr")
    reply = ask(client, path, view(), drawn(told=[]))
    assert reply.status_code == 422 and "beside the buttons" in reply.get_json()["error"], reply.get_json()


@pytest.mark.parametrize("matrix", ["csr", "csc", "dense"])
def test_a_gene_that_stands_twice_has_its_values_twice(served, tmp_path, matrix):
    folder, client = served
    path, group, values = made(folder, "t.zarr", matrix)
    genes = [GENES[0], GENES[1], GENES[0]]
    figure, _ = run(script_of(client, path, view(), drawn("mean", "sum", genes=genes)), tmp_path / "run")
    close(figure["color"], expected(values, group, "mean")[:, [0, 1, 0]])
    close(figure["size"], expected(values, group, "sum")[:, [0, 1, 0]])


def test_a_small_group_is_marked_as_on_the_page(served, tmp_path):
    folder, client = served
    counts = {"one": 1, "nine": 9, "ten": 10, "rest": 40}
    obs = pd.DataFrame({COLUMN: pd.Categorical([n for n, c in counts.items() for _ in range(c)], categories=list(counts))},
                       index=[f"c{i}" for i in range(sum(counts.values()))])
    values = np.random.default_rng(1).poisson(2, size=(len(obs), 5)).astype("float32")
    path = folder / "m.zarr"
    with anndata.settings.override(zarr_write_format=2):
        anndata.AnnData(X=sparse.csr_matrix(values), obs=obs, var=pd.DataFrame(index=GENES)).write_zarr(path)
    d = drawn("sd", "count", names=list(counts), smallUnder=10)
    d["groups"] = [{"name": n, "value": n, "color": "#112233"} for n in counts]
    d["legendOrder"] = [0, 1, 2, 3]
    figure, said = run(script_of(client, path, view(), d), tmp_path / "run")
    assert "Warning" not in said, said
    assert figure["y"] == ["one small", "nine small", "ten", "rest"]
    assert [name for name, _ in figure["legend"]] == list(counts)          # the page's legend does not carry the mark
    np.testing.assert_allclose(figure["color"][0], 0)                        # one cell has no spread
    np.testing.assert_allclose(figure["size"], np.repeat([[c] for c in counts.values()], 5, axis=1))
    d["smallUnder"] = 0
    figure, _ = run(script_of(client, path, view(), d), tmp_path / "unmarked")
    assert figure["y"] == list(counts)


def test_a_zoomed_matrix_is_refused(served):
    folder, client = served
    path, _, _ = made(folder, "z.zarr")
    v = view()
    v["layout"]["panelConfigs"][PID]["viewport2D"] = {"axes": "k", "xrange": [0, 1], "yrange": [0, 1]}
    reply = ask(client, path, v, drawn())
    assert reply.status_code == 422 and "zoomed" in reply.get_json()["error"], reply.get_json()


@pytest.mark.parametrize("matrix", ["csr", "dense"])
def test_a_group_without_any_value_of_a_gene_has_none_not_zero(served, tmp_path, matrix):
    folder, client = served
    names = ["one", "quiet", "rest"]
    group = ["one"] + ["quiet"] * 3 + ["rest"] * 20
    values = np.random.default_rng(2).poisson(2, size=(len(group), 5)).astype("float32") + 1
    values[0, 1] = np.nan                   # the only cell of "one" has no value of the second gene
    values[1:4, 2] = 0                      # "quiet" has values of the third, none above the limit: that stays a 0
    obs = pd.DataFrame({COLUMN: pd.Categorical(group, categories=names)}, index=[f"c{i}" for i in range(len(group))])
    path = folder / "n.zarr"
    with anndata.settings.override(zarr_write_format=2):
        anndata.AnnData(X={"csr": sparse.csr_matrix, "dense": np.asarray}[matrix](values), obs=obs, var=pd.DataFrame(index=GENES)).write_zarr(path)
    for number, (color, size, scaling) in enumerate((("mean", "sum", "none"), ("sum", "sd", "none"), ("sd", "mean_expressing", "none"),
                                                     ("mean_expressing", "fraction_of_cells", "none"), ("fraction_of_cells", "mean_vs_rest", "none"),
                                                     ("mean_vs_rest", "count", "none"), ("count", "mean", "none"), ("sum", "sd", "var"))):
        d = drawn(color, size, scaling, names=names)
        d["groups"] = [{"name": n, "value": n, "color": "#112233"} for n in names]
        d["legendOrder"] = [0, 1, 2]
        figure, said = run(script_of(client, path, view(), d), tmp_path / str(number))
        assert "Warning" not in said, (color, size, scaling, said)
        for key, stat_name in (("color", color), ("size", size)):
            got = np.asarray(figure[key], dtype=float)
            assert np.isnan(got[0, 1]) == (stat_name != "count"), (key, stat_name, got)
            if stat_name in ("sum", "fraction_of_cells", "mean_expressing") and scaling == "none":
                assert got[1, 2] == 0, (key, stat_name, got)
