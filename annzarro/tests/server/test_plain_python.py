"""The short matplotlib file of a Cell Plot: it runs, it holds the data's own numbers, and no name from the data does anything in it.

Each file is run in a process of its own with the backend ``Agg``. What it drew is read back from the figure at ``savefig``. The legend
of that process behaves as matplotlib's before 3.10 did, which left a label that begins with "_" out: the file must not depend on the
new behaviour.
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

from annzarro.core import subset  # noqa: E402
from annzarro.tests.server.test_share_guest import guest, site  # noqa: E402,F401  (a site with accounts and share links)

CELLS = 120
#: group names that a file, or matplotlib, would read as something else
HOSTILE = ['quote " and \' and \\ back', "two\nlines # not a comment", "'''\"\"\"; import os", "sep\u2028arator \u202e", "_hidden",
           "$\\frac{$", "cost $a$ and $b$", "plain"]
HIDDEN = "a group the user hid"
GENE = 'g"); raise SystemExit(7)  # $x$'
COLUMN = 'col "x" # $a_{$'       # no newline or backslash: the viewer does not open such a column
EMBEDDING = "X_\" + str(1) + \""
RUNNER = r'''
import json, runpy, sys
import numpy as np
from matplotlib.figure import Figure
legend, savefig = Figure.legend, Figure.savefig

def old_legend(self, handles, labels, *args, **kwargs):
    kept = [(h, l) for h, l in zip(handles, labels) if not l.startswith("_")]
    return legend(self, [h for h, _ in kept], [l for _, l in kept], *args, **kwargs)

def ends(ax):
    """The drawn colors of the lowest and the highest value, where the points have values."""
    for c in ax.collections:
        if c.get_array() is not None:
            v = np.ma.filled(np.ma.asarray(c.get_array(), dtype=float), np.nan)
            if not np.isfinite(v).any():
                return None
            faces = c.get_facecolors()
            return [[round(float(q) * 255) for q in faces[int(i)][:3]] for i in (np.nanargmin(v), np.nanargmax(v))]

def blanks(ax):
    """The drawn colors of the points without a value, and how many there are."""
    for c in ax.collections:
        if c.get_array() is not None:
            v = np.ma.filled(np.ma.asarray(c.get_array(), dtype=float), np.nan)
            faces = c.get_facecolors()
            return [int((~np.isfinite(v)).sum()), sorted({tuple(round(float(q) * 255) for q in faces[i][:3]) for i in np.flatnonzero(~np.isfinite(v))})]

def told(self, *args, **kwargs):
    savefig(self, *args, **kwargs)
    ax = self.axes[0]
    def plain(a):
        return None if a is None else np.ma.filled(np.ma.asarray(a, dtype=float), np.nan).tolist()
    json.dump({"x": ax.get_xlabel(), "y": ax.get_ylabel(), "bar": [a.get_ylabel() for a in self.axes[1:]],
               "legend": [t.get_text() for g in self.legends for t in g.get_texts()],
               "legend_title": [g.get_title().get_text() for g in self.legends],
               "faces": [[round(float(q) * 255) for q in c.get_facecolors()[0][:3]] if len(c.get_facecolors()) and c.get_array() is None
                         else None for c in ax.collections],
               "xlim": list(ax.get_xlim()), "ylim": list(ax.get_ylim()), "colors": ends(ax), "blanks": blanks(ax),
               "ticks": [t.get_text() for a in self.axes[1:] for t in a.get_yticklabels()],
               # shown: the left axis line, the x tick labels, the x tick marks; and the number of lines drawn (the zero lines)
               "axes": [ax.spines["left"].get_visible(), ax.xaxis.get_major_ticks()[0].label1.get_visible(),
                        ax.xaxis.get_major_ticks()[0].tick1line.get_visible() and ax.xaxis.get_major_ticks()[0].tick1line.get_markersize() > 0,
                        len(ax.lines)],
               "points": [plain(c.get_offsets()) for c in ax.collections], "values": [plain(c.get_array()) for c in ax.collections],
               # a legend beside the plot: where the plot's right edge and the legend's left and right edges are, in figure widths
               "edges": [[ax.get_position().x1, g.get_window_extent().x0 / self.bbox.width, g.get_window_extent().x1 / self.bbox.width]
                         for g in self.legends]},
              open("figure.json", "w"))

Figure.legend, Figure.savefig = old_legend, told
runpy.run_path(sys.argv[1], run_name="__main__")
'''


def made(folder, name, matrix="csr", zarr_format=2, groups=None):
    """A store whose names are hostile (or ``groups``), and what is in it."""
    rng = np.random.default_rng(0)
    names = list(groups or [*HOSTILE, HIDDEN])
    group = [names[i % len(names)] for i in range(CELLS)]
    for i in range(0, CELLS, 17):
        group[i] = None
    counts = rng.poisson(1.0, size=(CELLS, 5)).astype("float32")
    data = anndata.AnnData(X={"csr": sparse.csr_matrix, "csc": sparse.csc_matrix, "dense": np.asarray}[matrix](counts),
                           obs=pd.DataFrame({COLUMN: pd.Categorical(group, categories=names), "depth": rng.normal(size=CELLS)},
                                            index=[f"c{i}" for i in range(CELLS)]),
                           var=pd.DataFrame(index=["g0", "g1", GENE, "g3", "g4"]))
    data.obsm[EMBEDDING] = rng.normal(size=(CELLS, 2)).astype("float32")
    path = folder / name
    if name.endswith(".h5ad"):
        data.write_h5ad(path)
    else:
        with anndata.settings.override(zarr_write_format=zarr_format):
            data.write_zarr(path)
    return path, data


def settings(color, **more):
    return {"x": {"type": "obsm", "key": EMBEDDING, "column": "0"}, "y": {"type": "obsm", "key": EMBEDDING, "column": "1"},
            "z": None, "color": color, **more}


def view(color, subset_spec=None, **more):
    return {"v": 1, "constants": {}, "subset": subset_spec, "layout": {"panelConfigs": {"cell-plot-1": settings(color, **more)}}}


GROUPS = {"type": "obs", "key": COLUMN, "column": ""}


def drawn(**more):
    """As the page sends it: every group shown but the hidden one, which is counted."""
    groups = [{"name": n, "color": f"#1122{i:02x}"} for i, n in enumerate(HOSTILE)] + [{"name": "NA", "color": "rgba(200, 200, 200, 1.)",
                                                                                      "missing": True}]
    return {"xTitle": "x $\\frac{$", "yTitle": "y\n'''", "size": 4.5, "opacity": 0.8, "width": 700, "height": 500, "scale": 1,
            "legend": True, "colorTitle": COLUMN, "groups": groups, "others": 1, "told": ["shown", "focused", "values"], **more}


def ask(client, dataset, v, d):
    return client.post("/api/v1/export/plain-python", query_string={"dataset_path": dataset}, json={"view": v, "panel": "cell-plot-1", "drawn": d})


@pytest.fixture
def served(tmp_path, monkeypatch):
    from annzarro.server.core import create_app
    monkeypatch.setenv("ANNZARRO_HOME", str(tmp_path / "home"))
    (tmp_path / "data").mkdir()
    app = create_app({"data_dir": str(tmp_path / "data"), "auth_enabled": False})
    return tmp_path / "data", app.test_client()


def script_of(client, path, v, d):
    reply = ask(client, path.name, v, d)
    assert reply.status_code == 200, reply.get_json()
    return reply.get_json()["script"]


def run(script, folder, code=0, name="cell-plot-1"):
    folder.mkdir(exist_ok=True)
    (folder / "plot.py").write_text(script, encoding="ascii")
    (folder / "runner.py").write_text(RUNNER, encoding="ascii")
    env = dict(os.environ, MPLBACKEND="Agg", MPLCONFIGDIR=str(folder / "mpl"))
    done = subprocess.run([sys.executable, "runner.py", "plot.py"], cwd=folder, env=env, capture_output=True, text=True, encoding="utf-8", timeout=300)
    assert done.returncode == code, done.stdout + done.stderr
    if code:
        return done.stderr
    assert (folder / f"{name}.png").stat().st_size > 1000
    return json.loads((folder / "figure.json").read_text()), done.stderr


def sorted_points(a):
    return sorted(map(tuple, np.round(np.asarray(a, dtype=float).reshape(-1, 2), 5).tolist()))


@pytest.mark.parametrize("name,matrix,zarr_format", [("a.zarr", "csr", 2), ("b.zarr", "csc", 3), ("c.h5ad", "dense", 0)])
def test_every_group_shown_stands_in_the_legend_under_its_own_name_with_its_own_cells(served, tmp_path, name, matrix, zarr_format):
    folder, client = served
    path, data = made(folder, name, matrix, zarr_format)
    script = script_of(client, path, view(GROUPS), drawn())
    assert script.isascii() and HIDDEN not in script
    figure, said = run(script, tmp_path / "run")
    assert figure["legend"] == [*HOSTILE, "NA"] and figure["legend_title"] == [COLUMN]
    assert (figure["x"], figure["y"]) == ("x $\\frac{$", "y\n'''")
    xy, group = data.obsm[EMBEDDING], data.obs[COLUMN]
    for name_, points in zip([*HOSTILE, None], figure["points"]):
        here = group.isna().to_numpy() if name_ is None else (group == name_).to_numpy()
        assert sorted_points(points) == sorted_points(xy[here]), name_
    assert "UserWarning" not in said, said


@pytest.mark.parametrize("matrix,zarr_format", [("csr", 2), ("csc", 3), ("dense", 2), ("csr", 0)])
def test_a_gene_colour_and_a_gene_axis_hold_that_gene(served, tmp_path, matrix, zarr_format):
    folder, client = served
    path, data = made(folder, "g.zarr" if zarr_format else "g.h5ad", matrix, zarr_format)
    gene = {"type": "layer", "key": "X", "column": GENE, "locked": True}
    v = view(gene)
    v["layout"]["panelConfigs"]["cell-plot-1"]["x"] = {"type": "obs", "key": "depth", "column": ""}
    scale = [[0, "rgb(0,0,0)"], [1, "#ff0000"]]
    figure, _ = run(script_of(client, path, v, drawn(groups=None, colorTitle=GENE, numeric={"scale": scale, "min": 0, "max": 4, "order": "value"})),
                    tmp_path / "run")
    values = data[:, GENE].X
    values = np.ravel(values.toarray() if sparse.issparse(values) else values)
    got = sorted(zip(np.round(np.asarray(figure["points"][0])[:, 0], 5).tolist(), figure["values"][0]))
    assert got == sorted(zip(np.round(data.obs["depth"].to_numpy(), 5).tolist(), values.astype(float).tolist()))
    assert figure["bar"] == [GENE]
    drawn_order = figure["values"][0]
    assert drawn_order == sorted(drawn_order), "the strongest on top"


@pytest.mark.parametrize("locked,title", [(False, "g3"), (True, GENE)], ids=["follows the focused gene", "locked to its own"])
def test_the_gene_is_the_one_the_plot_shows(served, tmp_path, locked, title):
    folder, client = served
    path, data = made(folder, "f.zarr")
    v = view({"type": "layer", "key": "X", "column": GENE, "locked": locked})
    v["constants"] = {"focusedGene": "g3"}
    scale = [[0, "#000000"], [1, "#ff0000"]]
    figure, _ = run(script_of(client, path, v, drawn(groups=None, numeric={"scale": scale, "min": 0, "max": 4, "order": None})), tmp_path / "run")
    assert figure["values"][0] == np.ravel(data[:, title].X.toarray()).astype(float).tolist()


def test_a_long_group_name_stands_whole_beside_the_plot_not_over_it(served, tmp_path):
    folder, client = served
    names = ["B cells", "CD8-positive, alpha-beta effector memory T cell, CD45RO-positive (terminally differentiated)", "NK"]
    path, _ = made(folder, "l.zarr", groups=names)
    shown = [{"name": n, "color": "#0072b2", "missing": False} for n in names]
    figure, said = run(script_of(client, path, view(GROUPS), drawn(groups=shown, others=0)), tmp_path / "run")
    assert "collapsed" not in said, said
    assert figure["legend"] == [*names]
    [[plot_right, left, right]] = figure["edges"]
    assert plot_right <= left and right <= 1.001, figure["edges"]


RING = {"size": 9.0, "color": None, "edge": "#ff0000", "width": 2.0, "opacity": 1.0}


def ringed(cell="c5", **subset_spec):
    v = view(GROUPS, subset_spec or None)
    v["constants"] = {"focusedCell": cell}
    return v


@pytest.mark.parametrize("name,fmt", [("r.zarr", 2), ("r3.zarr", 3), ("r.h5ad", 0)])
def test_the_focused_cell_is_ringed_where_it_lies_also_outside_the_sample(served, tmp_path, name, fmt):
    folder, client = served
    path, data = made(folder, name, zarr_format=fmt)
    at = np.asarray(data.obsm[EMBEDDING], dtype=float)[5].tolist()
    script = script_of(client, path, ringed(), drawn(ring=RING))
    figure, said = run(script, tmp_path / "all")
    assert figure["points"][-1] == [at] and "no ring" not in said, said
    sample, _ = subset.select_indices(CELLS, subset.parse_spec(json.dumps({"n": 30, "seed": 0})), lambda name: None)
    other = next(i for i in range(CELLS) if i not in set(sample.tolist()))
    figure, _ = run(script_of(client, path, ringed(f"c{other}", n=30, seed=0, part=0), drawn(ring=RING)), tmp_path / "some")
    assert figure["points"][-1] == [np.asarray(data.obsm[EMBEDDING], dtype=float)[other].tolist()]


def test_a_focused_cell_that_is_gone_is_not_ringed_and_is_named(served, tmp_path):
    folder, client = served
    path, _ = made(folder, "g.zarr")
    cell = 'gone"\n# cell'
    figure, said = run(script_of(client, path, ringed(cell), drawn(ring=RING)), tmp_path / "run")
    assert figure["points"][-1] == [] and ascii(cell) in said and "no ring" in said, said


def test_of_two_cells_of_one_name_the_first_is_ringed_as_on_the_page(served, tmp_path):
    folder, client = served
    path, data = made(folder, "twin.zarr")
    sample, _ = subset.select_indices(CELLS, subset.parse_spec(json.dumps({"n": 30, "seed": 0})), lambda name: None)
    shown = sorted(sample.tolist())
    left_out = next(i for i in range(CELLS) if i not in shown)
    names = [f"c{i}" for i in range(CELLS)]
    names[left_out] = names[shown[-1]] = names[CELLS - 1 if CELLS - 1 != shown[-1] else CELLS - 2] = "twin"
    data.obs_names = names
    with anndata.settings.override(zarr_write_format=2, allow_write_nullable_strings=True):
        data.write_zarr(folder / "twin2.zarr")
    at = np.asarray(data.obsm[EMBEDDING], dtype=float)
    first = names.index("twin")
    figure, _ = run(script_of(client, folder / "twin2.zarr", ringed("twin"), drawn(ring=RING)), tmp_path / "all")
    assert figure["points"][-1] == [at[first].tolist()], "one ring, on the first of that name"
    # a sample: the page rings the first of that name among the cells it shows
    figure, _ = run(script_of(client, folder / "twin2.zarr", ringed("twin", n=30, seed=0, part=0), drawn(ring=RING)), tmp_path / "some")
    assert figure["points"][-1] == [at[next(i for i in shown if names[i] == "twin")].tolist()]


@pytest.mark.parametrize("told,refused", [([], True), (["shown", "values"], True), (["focused"], True), (["shown", "focused"], False),
                                          (["shown", "focused", "values"], False)])
def test_no_file_names_a_cell_the_line_beside_the_buttons_does_not_say(served, told, refused):
    folder, client = served
    path, _ = made(folder, "told.zarr")
    reply = ask(client, path, ringed("c5"), drawn(ring=RING, told=told))
    assert reply.status_code == (422 if refused else 200), reply.get_json()
    assert ("script" in reply.get_json()) != refused


@pytest.mark.parametrize("told,refused", [([], True), (["shown", "focused"], True), (["values"], True), (["shown", "values"], False)])
def test_a_gene_plot_says_that_it_names_the_cell_whose_values_it_reads(served, told, refused):
    folder, client = served
    path, _ = made_genes(folder, "told-genes.zarr", 2)
    d = drawn(groups=None, others=0, numeric={"scale": [[0, "#000000"], [1, "#ff0000"]], "min": 0, "max": 9, "order": None}, told=told)
    reply = client.post("/api/v1/export/plain-python", query_string={"dataset_path": path.name},
                        json={"view": gene_view(row("X"), row("dense"), row("X")), "panel": "gene-plot-1", "drawn": d})
    assert reply.status_code == (422 if refused else 200), reply.get_json()


NUMBERS = {"scale": [[0, "#000000"], [1, "#ff0000"]], "min": 0, "max": 9, "order": None}


@pytest.mark.parametrize("log", [False, True])
@pytest.mark.parametrize("hide", [False, True])
def test_a_number_that_is_none_or_not_finite_is_drawn_or_taken_away_as_on_the_page(served, tmp_path, hide, log):
    folder, client = served
    path, data = made(folder, "v.zarr")
    values = np.arange(1, CELLS + 1, dtype=float)
    values[[0, 1]], values[2], values[3] = np.nan, np.inf, -np.inf
    data.obs["gaps"] = values
    with anndata.settings.override(zarr_write_format=2):
        data.write_zarr(folder / "gaps.zarr")
    color = {"type": "obs", "key": "gaps", "column": "", **({"log": True} if log else {})}
    v = view(color, hideNaN=hide)
    figure, said = run(script_of(client, folder / "gaps.zarr", v, drawn(groups=None, others=0, numeric=NUMBERS)), tmp_path / "run")
    assert "Warning" not in said, said
    assert len(figure["points"][0]) == (CELLS - 4 if hide else CELLS)
    # the page's color of a point without a value on a numeric scale is Plotly's dark gray
    assert figure["blanks"] == ([0, []] if hide else [4, [[68, 68, 68]]])


def test_a_plot_without_a_single_value_is_drawn(served, tmp_path):
    folder, client = served
    path, data = made(folder, "w.zarr")
    data.obs["gaps"] = np.full(CELLS, np.nan)
    with anndata.settings.override(zarr_write_format=2):
        data.write_zarr(folder / "none.zarr")
    d = drawn(groups=None, others=0, numeric=NUMBERS)
    figure, _ = run(script_of(client, folder / "none.zarr", view({"type": "obs", "key": "gaps", "column": ""}), d), tmp_path / "run")
    assert figure["blanks"] == [CELLS, [[68, 68, 68]]]


def test_a_gene_plot_says_genes_where_it_refuses(served):
    folder, client = served
    path, _ = made_genes(folder, "words.zarr", 2)
    v = gene_view(row("X"), row("dense"), row("X"))
    v["layout"]["panelConfigs"]["gene-plot-1"]["hideOutliers"] = True
    reply = client.post("/api/v1/export/plain-python", query_string={"dataset_path": path.name},
                        json={"view": v, "panel": "gene-plot-1", "drawn": drawn()})
    assert "genes outside the color range are left out" in reply.get_json()["error"], reply.get_json()


def test_without_a_ring_the_focused_cell_is_not_in_the_file(served):
    folder, client = served
    path, _ = made(folder, "n.zarr")
    script = script_of(client, path, ringed("c5"), drawn())
    assert "FOCUS" not in script and "'c5'" not in script
    assert "FOCUS = 'c5'\n" in script_of(client, path, ringed("c5"), drawn(ring=RING)), "control"


def test_a_dataset_at_a_web_address_is_refused_with_the_reason(served):
    _, client = served
    reply = client.post("/api/v1/export/plain-python", query_string={"dataset_path": "https://example.org/a.zarr"},
                        json={"view": view(GROUPS), "panel": "cell-plot-1", "drawn": drawn()})
    if reply.status_code == 422:
        assert reply.get_json()["error"] == "No plain Python for this plot: this dataset is read from a web address."
    else:       # a server that opens no web address says so before
        assert reply.status_code in (400, 403, 404), reply.get_data(as_text=True)


def test_where_the_path_is_not_shown_the_page_is_told_that_the_name_stands_alone(served):
    folder, client = served
    path, _ = made(folder, "p.zarr")
    reply = client.post("/api/v1/export/plain-python", query_string={"dataset_path": path.name}, headers={"X-Forwarded-For": "1.2.3.4"},
                        json={"view": view(GROUPS), "panel": "cell-plot-1", "drawn": drawn()})
    assert "DATASET = 'p.zarr'\n" in reply.get_json()["script"]
    assert reply.get_json()["note"].startswith("The script holds the dataset's name alone")


def test_a_panel_name_beyond_ascii_writes_no_file(served):
    folder, client = served
    path, _ = made(folder, "n.zarr")
    name = "cell-plot-\u00e9"
    v = view(GROUPS)
    v["layout"]["panelConfigs"] = {name: v["layout"]["panelConfigs"]["cell-plot-1"]}
    reply = client.post("/api/v1/export/plain-python", query_string={"dataset_path": path.name}, json={"view": v, "panel": name, "drawn": drawn()})
    assert reply.status_code == 400, reply.get_data(as_text=True)


def test_a_sample_is_the_same_cells_the_server_shows(served, tmp_path):
    folder, client = served
    path, data = made(folder, "s.zarr")
    spec = {"n": 40, "seed": 3}
    reply = ask(client, path.name, view(GROUPS, spec), drawn())
    assert reply.get_json()["note"] == "The figure shows a sample of 40 of 120 cells; the script takes the same ones."
    assert "# The figure shows a sample: 40 of 120 cells." in reply.get_json()["script"]
    figure, _ = run(reply.get_json()["script"], tmp_path / "run")
    rows, _info = subset.select_indices(CELLS, subset.parse_spec(json.dumps(spec)), lambda name: None)
    assert sorted_points(np.concatenate([np.asarray(p).reshape(-1, 2) for p in figure["points"]])) == sorted_points(
        data.obsm[EMBEDDING][rows][data.obs[COLUMN].iloc[rows].ne(HIDDEN).to_numpy()])


def test_data_that_changed_draws_and_says_what_changed(served, tmp_path):
    folder, client = served
    path, data = made(folder, "d.zarr")
    script = script_of(client, path, view(GROUPS), drawn())
    import shutil
    shutil.rmtree(path)
    fewer = data[:100].copy()
    fewer.obs[COLUMN] = fewer.obs[COLUMN].cat.rename_categories({"plain": "renamed"})
    fewer.write_zarr(path)
    figure, said = run(script, tmp_path / "run")
    assert "100 cells, 120 when this was written" in said
    assert "These groups are not in the data any more: ['plain']" in said and "1 other groups then, 2 now" in said
    assert "renamed" not in figure["legend"], "a group the figure did not name is counted, not drawn"


def test_a_missing_dataset_stops_with_a_sentence_that_names_the_line(served, tmp_path):
    folder, client = served
    path, _ = made(folder, "m.zarr")
    script = script_of(client, path, view(GROUPS), drawn())
    assert f"DATASET = {ascii(str(path))}" in script and script.count(str(path)) == 1
    said = run(script.replace(ascii(str(path)), ascii(str(path) + ".gone")), tmp_path / "run", code=1)
    assert "Put its path in the line DATASET" in said


@pytest.mark.parametrize("change,reason", [
    ({"tableFilter": "cell-table-1"}, "a table filters the cells"),
    ({"hideOutliers": True}, "cells outside the color range are left out"),
    ({"x": {"type": "obsp", "key": "near", "column": ""}}, "the x axis comes from a cell-by-cell matrix"),
    ({"color": {"type": "gene-score", "key": "s", "column": ""}}, "the color comes from a gene signature"),
])
def test_what_the_file_cannot_draw_is_said_and_nothing_is_written(served, change, reason):
    folder, client = served
    path, _ = made(folder, "n.zarr")
    v = view(GROUPS)
    v["layout"]["panelConfigs"]["cell-plot-1"].update(change)
    reply = ask(client, path.name, v, drawn())
    assert reply.status_code == 422 and reply.get_json()["error"] == f"No plain Python for this plot: {reason}."
    assert "script" not in reply.get_json()


def test_who_came_by_a_share_link_gets_no_file(site):  # noqa: F811
    app, data = site
    path = os.path.join(data, "a.zarr")
    _, client = guest(app, path)
    assert client.get("/api/v1/data/obs", query_string={"dataset_path": path}).status_code == 200, "control: the link reads the dataset"
    reply = client.post("/api/v1/export/plain-python", query_string={"dataset_path": path},
                        json={"view": view(GROUPS), "panel": "cell-plot-1", "drawn": drawn()})
    assert reply.status_code in (401, 403, 404), reply.status_code
    assert "script" not in (reply.get_json(silent=True) or {})


CELL = 'cell "2\'\'\' \\ # $x$'       # a cell's name goes into a Gene Plot's file


@pytest.mark.parametrize("hide", [False, True])
def test_a_log_color_with_no_value_above_zero_has_no_value_as_on_the_page(served, tmp_path, hide):
    folder, client = served
    path, data = made(folder, "v.zarr")
    data.obs["zeros"] = np.where(np.arange(CELLS) % 5, 0.0, -1.0)
    with anndata.settings.override(zarr_write_format=2):
        data.write_zarr(folder / "zeros.zarr")
    v = view({"type": "obs", "key": "zeros", "column": "", "log": True}, hideNaN=hide)
    figure, said = run(script_of(client, folder / "zeros.zarr", v, drawn(groups=None, others=0, numeric=NUMBERS)), tmp_path / "run")
    assert "Warning" not in said, said
    assert figure["blanks"] == ([0, []] if hide else [CELLS, [[68, 68, 68]]])


def made_genes(folder, name, fmt):
    """30 genes, one with a hostile name, a cell with one too, and the matrices a Gene Plot reads."""
    rng = np.random.default_rng(1)
    genes = [GENE if i == 7 else f"g{i}" for i in range(30)]
    cells = [CELL if i == 2 else f"c{i}" for i in range(12)]
    counts = rng.poisson(1.0, size=(12, 30)).astype("float32")
    data = anndata.AnnData(X=sparse.csr_matrix(counts), obs=pd.DataFrame(index=cells), var=pd.DataFrame(index=genes))
    data.layers["dense"] = rng.normal(size=(12, 30)).astype("float32")
    data.layers["by gene"] = sparse.csc_matrix(counts * 3)
    data.varm[EMBEDDING] = rng.normal(size=(30, 2)).astype("float32")
    data.varp["pairs"] = rng.normal(size=(30, 30)).astype("float32")      # not symmetric: a row is not a column
    path = folder / name
    if name.endswith(".h5ad"):
        data.write_h5ad(path)
    else:
        with anndata.settings.override(zarr_write_format=fmt):
            data.write_zarr(path)
    return path, data


def gene_view(x, y, color):
    config = {"x": x, "y": y, "z": None, "color": color}
    return {"v": 1, "constants": {"focusedCell": CELL, "focusedGene": GENE}, "layout": {"panelConfigs": {"gene-plot-1": config}}}


def row(key):
    return {"type": "layer", "key": key, "column": ""}


@pytest.mark.parametrize("name,fmt", [("r.zarr", 2), ("r3.zarr", 3), ("r.h5ad", 0)])
def test_a_gene_plot_holds_the_cells_values_and_the_genes_row_of_pairs(served, tmp_path, name, fmt):
    folder, client = served
    path, data = made_genes(folder, name, fmt)
    at = data.obs_names.get_loc(CELL)
    values = {"X": data.X.toarray()[at], "dense": data.layers["dense"][at], "by gene": data.layers["by gene"].toarray()[at],
              "pairs": data.varp["pairs"][data.var_names.get_loc(GENE)]}
    pairs = {"type": "varp", "key": "pairs", "column": ""}
    for number, (x, y, color) in enumerate((("X", "dense", "by gene"), ("by gene", "X", "pairs"))):
        v = gene_view(row(x), row(y), pairs if color == "pairs" else row(color))
        d = drawn(groups=None, others=0, numeric={"scale": [[0, "#000000"], [1, "#ff0000"]], "min": -3, "max": 9, "order": None}, ring=RING)
        reply = client.post("/api/v1/export/plain-python", query_string={"dataset_path": path.name},
                            json={"view": v, "panel": "gene-plot-1", "drawn": d})
        assert reply.status_code == 200, reply.get_json()
        script = reply.get_json()["script"]
        assert script.isascii() and reply.get_json()["note"].count("sample") == 0
        figure, said = run(script, tmp_path / str(number), name="gene-plot-1")
        assert "Warning" not in said, said
        points = np.asarray(figure["points"][0])
        assert points[:, 0] == pytest.approx(values[x].astype(float)) and points[:, 1] == pytest.approx(values[y].astype(float))
        assert figure["values"][0] == pytest.approx(values[color].astype(float).tolist())
        g = data.var_names.get_loc(GENE)
        assert figure["points"][-1] == [pytest.approx([values[x][g], values[y][g]])], "the focused gene is ringed"
