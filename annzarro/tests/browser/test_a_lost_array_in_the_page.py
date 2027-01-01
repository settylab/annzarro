"""A dataset of which a column, an embedding or the expression is gone from the disk while its listing still names it: a user opens a link to it.

The plot or the table of what is gone says so by name; a plot without its color is gray and its image says why; `annzarro export` writes no file of it and ends with the reason.

Needs Playwright; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1. ANNZARRO_BROWSERS=chromium,firefox,webkit asks more engines (default chromium).
"""
import base64
import json
import os
import shutil
import subprocess
import sys
import urllib.parse

import anndata
import h5py
import numpy as np
import pytest
import zarr
from PIL import Image

from annzarro.export import encode_view_payload, read_recipe
from annzarro.tests.browser.loading_helpers import FIXTURE, REPO, start_server
from annzarro.tests.browser.test_image_and_its_recipe import _press
from annzarro.tests.browser.test_gene_plot_while_other_cells_are_chosen import page  # noqa: F401  (a fixture, one for each engine)
from annzarro.tests.ui_helpers import wait_for_open, wait_until_settled
from annzarro.tests.zarr_compat import open_group, write_array

UMAP = {"x": {"type": "obsm", "key": "X_umap", "column": "0"}, "y": {"type": "obsm", "key": "X_umap", "column": "1"}, "z": None}
CELL_TYPE, COUNTS, GENE = ({"type": "obs", "key": "cell_type", "column": ""}, {"type": "obs", "key": "total_counts", "column": ""}, {"type": "layer", "key": "X", "column": "GENE004"})
#: What is gone -> what the panel that needs it shows
CASES = {"obs/cell_type/codes": {"color": CELL_TYPE}, "obs/total_counts": {"color": COUNTS}, "obsm/X_umap": {"color": CELL_TYPE}, "X": {"color": GENE}}
G = "gene-plot-G"
REMOVED = ("cut", "a_column_with_a_rather_long_name_whose_files_were_removed_later")
WORDS = "its files are not there"
SAID = "([id, words]) => document.querySelector(`.tile[data-tile-id='${id}']`).textContent.includes(words)"
COLORS = "(id) => new Set(document.querySelector(`.tile[data-tile-id='${id}'] .js-plotly-plot`).data.filter((t) => (t.x || []).length > 10).flatMap((t) => [].concat((t.marker || {}).color || []))).size"


def _view(gone, size=None):
    # beside it a plot and a table that need nothing of it, where there are any
    sound = {"color": COUNTS if gone != "obs/total_counts" else CELL_TYPE}
    configs = {"cell-plot-A": {"id": "cell-plot-A", "title": "A", **UMAP, **CASES[gone], **(size or {})}, "cell-plot-B": {"id": "cell-plot-B", "title": "B", **UMAP, **sound},
               "cell-table-C": {"id": "cell-table-C", "title": "C", "columns": [CASES[gone]["color"]]}}
    tiles = [{"type": "tile", "id": i, "controlsVisible": True} for i in configs]
    return {"v": 1, "layout": {"v": 1, "controlState": {i: True for i in configs}, "panelConfigs": configs, "hierarchy": [
        {"type": "split", "direction": "horizontal", "panes": [{"percentage": 33}] * 3, "children": tiles}]}}


def _with_a_broken_column(data):
    """A Zarr store and an .h5ad file of which the pieces of obs/broken are there and cannot be read."""
    store = data / "broken.zarr"
    shutil.copytree(FIXTURE, store)
    write_array(open_group(store / "obs", mode="a"), "broken", [1.0] * 200, dtype="f4")
    zarr.consolidate_metadata(str(store))
    pieces = [f for f in (store / "obs" / "broken").rglob("*") if f.is_file() and f.name not in ("zarr.json", ".zarray", ".zattrs")]
    assert pieces, "the case: a piece to break"
    for piece in pieces:
        piece.write_bytes(b"no such piece")
    cells = anndata.read_zarr(FIXTURE)
    cells.obs["broken"] = np.arange(200.0)
    cells.write_h5ad(data / "broken.h5ad", compression="gzip")
    with h5py.File(data / "broken.h5ad", "r+") as file:
        file["obs/broken"].id.write_direct_chunk((0,), b"no such piece")


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    def prepare(data):
        for gone in CASES:
            store = data / f"{gone.replace('/', '-')}.zarr"
            shutil.copytree(FIXTURE, store)
            zarr.consolidate_metadata(str(store))
            shutil.rmtree(os.path.join(store, *gone.split("/")))
        store = data / "genes.zarr"
        shutil.copytree(FIXTURE, store)
        genes = open_group(store / "var", mode="a")
        for i, name in enumerate(("a", "b", "c")):
            write_array(genes, name, [float((k * (7 + i)) % 20) for k in range(20)], dtype="f4")
        zarr.consolidate_metadata(str(store))
        shutil.rmtree(store / "var" / "c")
        store = data / "blank.zarr"
        shutil.copytree(FIXTURE, store)
        write_array(open_group(store / "obs", mode="a"), "blank", [float("nan")] * 200, dtype="f4")
        for name in REMOVED:
            write_array(open_group(store / "obs", mode="a"), name, [1.0] * 200, dtype="f4")
        zarr.consolidate_metadata(str(store))
        for name in REMOVED:
            shutil.rmtree(store / "obs" / name)
        _with_a_broken_column(data)
        store = data / "no-names.zarr"
        shutil.copytree(data / "genes.zarr", store)
        shutil.rmtree(store / "var" / "_index")
    root, proc, data = start_server(tmp_path_factory, prepare=prepare)
    yield root, data
    proc.terminate()
    proc.wait(20)


def _show(page, server, name, view):  # noqa: F811
    store = str(server[1] / name)
    payload = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
    page.goto(f"{server[0]}/?dataset_path={urllib.parse.quote(store, safe='/')}#view={payload}")
    wait_for_open(page, store)
    wait_until_settled(page)


def _said_whole(page, plot, size=None, words=WORDS):  # noqa: F811
    """The image of a press on Export says what is gone, inside its edges."""
    with page.expect_download(timeout=60000) as got:
        _press(page, plot, "svg", "full")
    with open(got.value.path(), encoding="utf-8") as file:
        svg = file.read()
    boxes = page.evaluate("""([svg, words]) => { const d = document.createElement('div'); d.innerHTML = svg; document.body.append(d); const at = d.querySelector('svg'), all = at.getBoundingClientRect();
        const said = [...d.querySelectorAll('.annotation-text')].filter((t) => t.textContent.replace(/\\s+/g, '').includes(words.replace(/\\s+/g, ''))).map((t) => t.getBoundingClientRect());
        d.remove(); return { size: [at.getAttribute('width'), at.getAttribute('height')], boxes: said.map((b) => [b.left - all.left, all.right - b.right, b.top - all.top]) }; }""", [svg, words])
    print("NOTICE", plot, size, boxes)
    assert boxes["boxes"] and all(min(box) >= 0 for box in boxes["boxes"]), "the image says it, whole"
    assert not size or boxes["size"] == ["380", "300"], "the case: a small image"


@pytest.mark.parametrize("size", [None, {"exportWidth": 380, "exportHeight": 300}], ids=["as it is", "small"])
@pytest.mark.parametrize("gone", CASES)
def test_it_is_said_where_it_would_have_been_drawn(page, server, gone, size):  # noqa: F811
    _show(page, server, f"{gone.replace('/', '-')}.zarr", _view(gone, size))
    page.wait_for_function(SAID, arg=["cell-plot-A", gone], timeout=30000)
    assert page.evaluate(SAID, ["cell-plot-A", WORDS]), "the plot says by name what is gone"
    if gone == "obsm/X_umap":
        assert page.evaluate(SAID, ["cell-plot-B", WORDS]) and page.locator(".tile[data-tile-id='cell-plot-A'] .js-plotly-plot").count() == 0, "no place, no points"
        return
    assert page.evaluate(COLORS, "cell-plot-A") <= 1 < page.evaluate(COLORS, "cell-plot-B"), "one gray beside a plot with its colors"
    cells = page.locator(".tile[data-tile-id='cell-table-C'] tbody td:nth-child(2)").all_inner_texts()
    assert len(cells) > 5 and not any(c.strip(" \u2013-") for c in cells), f"no value in the table: {cells[:3]}"
    csv = page.locator(".tile[data-tile-id='cell-table-C'] button:has-text('CSV')").first
    assert csv.is_disabled(), "no file of a table whose column could not be read"
    _said_whole(page, "cell-plot-A", size)


def _genes(color="c"):
    return {"v": 1, "layout": {"v": 1, "controlState": {G: True}, "hierarchy": [{"type": "tile", "id": G, "controlsVisible": True}],
            "panelConfigs": {G: {"id": G, "title": "G", "z": None, **{role: {"type": "var", "key": key, "column": ""} for role, key in (("x", "a"), ("y", "b"), ("color", color))}}}}}


def test_a_gene_plot_says_it_too(page, server, tmp_path):  # noqa: F811
    view = _genes()
    _show(page, server, "genes.zarr", view)
    page.wait_for_function(SAID, arg=[G, WORDS], timeout=30000)
    _said_whole(page, G)
    done, files = _export(server[1] / "genes.zarr", view, tmp_path)
    assert done.returncode != 0 and "var/c" in done.stderr and not files


def _export(store, view, tmp_path, link=None):
    (tmp_path / "set.json").write_text(json.dumps({"name": "s", "view": view}))
    env = dict(os.environ, PYTHONPATH=REPO + os.pathsep + os.environ.get("PYTHONPATH", ""))
    done = subprocess.run([sys.executable, "-m", "annzarro.cli", "export", str(store), "--panel-set", "http://localhost/#view=" + encode_view_payload(view) if link else str(tmp_path / "set.json"), "--format", "png", "--out", str(tmp_path / "out"), "--json"],
                          cwd=str(tmp_path), env=env, capture_output=True, text=True, timeout=300)
    return done, sorted(os.listdir(tmp_path / "out")) if (tmp_path / "out").is_dir() else []


@pytest.mark.parametrize("gone", CASES)
def test_the_command_writes_no_file_of_it(server, gone, tmp_path):
    done, files = _export(server[1] / f"{gone.replace('/', '-')}.zarr", _view(gone), tmp_path)
    print("EXPORT", gone, done.returncode, files, "ERR", done.stderr[-900:])
    assert done.returncode != 0 and WORDS in done.stderr and gone in done.stderr, "it ends with the reason"
    assert not [f for f in files if "plot-A" in f], "no image of the plot whose values are gone"
    assert len(files) == (0 if gone == "obsm/X_umap" else 1), "the other plot has its file"


NOT_THERE = {"type": "obs", "key": "not_there", "column": ""}
DOTS = {"version": 1, "mode": "dots", "cellAxis": CELL_TYPE, "sections": [{"gene": "GENE004"}, {"gene": "GENE005"}]}
#: What a view asks for that the dataset never had -> its panel, and the name the command gives as the reason
ASKED = {
    "a color": ("cell-plot-A", {**UMAP, "color": NOT_THERE}, "not_there"),
    "a color from an embedding": ("cell-plot-A", {**UMAP, "color": {"type": "obsm", "key": "X_other", "column": "0"}}, "X_other"),
    "a gene": ("cell-plot-A", {**UMAP, "color": {"type": "layer", "key": "X", "column": "NOGENE", "locked": True}}, "NOGENE"),
    "a layer": ("cell-plot-A", {**UMAP, "color": {"type": "layer", "key": "other", "column": "GENE004", "locked": True}}, "other"),
    "a grouping of a count plot": ("cell-count-A", {"version": 1, "mode": "bar", "x": {"source": NOT_THERE}}, "not_there"),
    "a grouping of a dot plot": ("cell-gene-A", {**DOTS, "cellAxis": NOT_THERE}, "not_there"),
    "a size": ("cell-gene-A", {**DOTS, "size": {"layer": "other", "stat": "fraction"}}, "other"),
}


def _beside(panel, config, tmp_path, store=FIXTURE):
    """The files of the command for a panel and a sound plot beside it."""
    configs = {panel: {"id": panel, "title": "A", **config}, "cell-plot-B": {"id": "cell-plot-B", "title": "B", **UMAP, "color": COUNTS}}
    done, files = _export(store, {"v": 1, "layout": {"v": 1, "controlState": {i: True for i in configs}, "panelConfigs": configs, "hierarchy": [
        {"type": "split", "direction": "horizontal", "panes": [{"percentage": 50}] * 2, "children": [{"type": "tile", "id": i, "controlsVisible": True} for i in configs]}]}}, tmp_path)
    print("ASKED", panel, config, done.returncode, files, "SAID", done.stderr[-700:])
    return done, files


@pytest.mark.parametrize("asked", ASKED)
def test_the_command_writes_no_file_of_a_plot_that_asks_for_what_was_never_there(server, asked, tmp_path):
    """A column renamed since the view was saved, or a view of another dataset."""
    panel, config, name = ASKED[asked]
    done, files = _beside(panel, config, tmp_path)
    assert done.returncode != 0 and name in done.stderr and [f for f in files if "plot-B" in f] == files and len(files) == 1
    assert panel != "cell-plot-A" or "Choose another color, or none." in done.stderr


@pytest.mark.parametrize("color", [None, {"type": "obs", "key": "blank", "column": ""}], ids=["none asked for", "a blank one"])
def test_a_plot_that_lacks_nothing_it_asks_for_has_its_file(server, color, tmp_path):
    done, files = _beside("cell-plot-A", {**UMAP, "color": color}, tmp_path, server[1] / "blank.zarr")
    assert done.returncode == 0 and len(files) == 2


def test_the_image_says_what_was_never_there(page, server):  # noqa: F811
    view = _view("obs/cell_type/codes")
    view["layout"]["panelConfigs"]["cell-plot-A"]["color"] = NOT_THERE
    _show(page, server, "blank.zarr", view)
    page.wait_for_function(SAID, arg=["cell-plot-A", "not_there"], timeout=30000)
    _said_whole(page, "cell-plot-A", words="No obs column 'not_there' in this dataset")


def test_a_gene_plot_with_no_name_at_all_has_none_and_the_command_says_why(server, tmp_path):
    done, files = _export(server[1] / "no-names.zarr", _genes("a"), tmp_path)
    print("NONE", done.returncode, files, done.stderr[-600:])
    assert done.returncode != 0 and "The names of the genes are not there" in done.stderr and not files


LONG = "a_column_with_a_rather_long_name_that_is_not_in_this_dataset_any_more"
MADE = """() => { const plotly = window.Plotly, made = plotly.newPlot; window.__made = []; plotly.newPlot = async function (div, data, layout, config) { const out = await made.apply(this, arguments);
    if (config && config._exportedPlot) { const from = div.getBoundingClientRect(), note = div.querySelector('g.annotation').getBoundingClientRect(); window.__made.push({ axes: div._fullLayout._size.h, top: note.top - from.top, said: div.querySelector('g.annotation').textContent }); }
    return out; }; }"""


@pytest.mark.parametrize("name, wrong", [(LONG, "not in this dataset"), ("cat", "not in this dataset"), (REMOVED[1], "failed to read"), (REMOVED[0], "failed to read")])
@pytest.mark.parametrize("width, height", [(300, 150), (300, 200), (600, 150), (600, 200), (600, 300), (1200, 800)])
def test_the_reason_leaves_a_low_image_its_plot(page, server, width, height, name, wrong):  # noqa: F811
    """A long reason in a small image: the axes keep their room, and what of the reason has none ends in an ellipsis; a larger image of the same plot says all of it."""
    view = _view("obs/total_counts", {"exportWidth": width, "exportHeight": height})
    view["layout"]["panelConfigs"]["cell-plot-A"]["color"] = {"type": "obs", "key": name, "column": ""}
    _show(page, server, "blank.zarr", view)
    page.wait_for_function(SAID, arg=["cell-plot-A", name], timeout=30000)
    page.evaluate(MADE)
    with page.expect_download(timeout=60000):
        _press(page, "cell-plot-A", "svg", "full")
    made = page.evaluate("() => window.__made")[-1]
    print("LOW", width, height, name, made)
    assert made["axes"] > height / 5 and made["top"] >= 0, "the points are to be seen, and the notice from its first line on"
    assert wrong in made["said"].replace("\xa0", " "), "a short line, too, says what is wrong"
    assert height < 800 or "…" not in made["said"] and name in made["said"]


@pytest.mark.parametrize("name, key, wrong", [("blank.zarr", "cat", "not in this dataset"), ("blank.zarr", "cut", "its files are not there"), ("broken.zarr", "broken", "failed to read"),
                                              ("broken.h5ad", "cat", "not in this dataset"), ("broken.h5ad", "broken", "failed to read")])
def test_no_image_names_a_folder_of_the_server(page, server, name, key, wrong):  # noqa: F811
    """An image is shown to others: it says what is wrong with the dataset, not where on the server it lies, neither in its words nor in the recipe it carries."""
    view = _view("obs/total_counts")
    view["layout"]["panelConfigs"]["cell-plot-A"]["color"] = {"type": "obs", "key": key, "column": ""}
    _show(page, server, name, view)
    page.wait_for_function(SAID, arg=["cell-plot-A", key], timeout=30000)
    with page.expect_download(timeout=60000) as got:
        _press(page, "cell-plot-A", "svg", "full")
    with open(got.value.path(), encoding="utf-8") as file:
        words = page.evaluate("""(svg) => [...new DOMParser().parseFromString(svg, 'image/svg+xml').querySelectorAll('text')].map((t) => t.textContent.replaceAll('\\u00a0', ' '))""", file.read())
    print("WORDS", name, key, [w for w in words if key in w])
    assert any(wrong in w for w in words), "it says what is wrong"
    folder = (str(server[1]), server[1].parent.name, f"/{name}")
    assert not any(part in w for w in words for part in folder), words
    for kind in ("svg", "png"):
        with page.expect_download(timeout=60000) as got:
            _press(page, "cell-plot-A", kind, "full")
        with open(got.value.path(), "rb") as file:
            held = file.read()
        recipe = json.dumps(read_recipe(got.value.path()))
        print("RECIPE", name, key, kind, len(recipe), json.loads(recipe).get("store"))
        assert name in recipe, "the case: it names the file"
        assert not any(part in recipe or part.encode() in held for part in folder), recipe


def test_a_low_image_counts_the_reasons_it_has_no_line_for(page, server):  # noqa: F811
    _show(page, server, "blank.zarr", _view("obs/total_counts"))
    page.evaluate(MADE)
    whole, *said = page.evaluate("""async (name) => { const { exportWithCoverage, coverageAnnotation } = await import('/static/js/utils/panel-surface.js'), { fullImage } = await import('/static/js/utils/plot-export.js');
        const { Coverage } = await import('/static/js/utils/coverage.js'), gd = document.querySelector(".tile[data-tile-id='cell-plot-A'] .js-plotly-plot");
        const gaps = [['filtered', 'rows', 66], ['empty', 'x', 32], ['filtered', 'levels', 12], ['unavailable', 'obs.' + name]].map(([reason, source, count]) => ({ reason, source, count, detail: 'No obs column', hides: count > 0 }));
        const note = coverageAnnotation(new Coverage({ shown: 90, total: 200, unit: 'cell', gaps })); await Plotly.relayout(gd, { annotations: [note] });
        for (const height of [100, 800]) await exportWithCoverage(gd, () => fullImage(gd, { format: 'svg', width: 300, height, scale: 1 })); return [note.text, ...window.__made]; }""", LONG)
    print("REASONS", whole, said)
    low, high = (one["said"].replace("\xa0", " ") for one in said)
    assert "90 of 200" in low and "not in this dataset" in low and low.endswith("and 3 more reasons"), "what is wrong first, the rest counted"
    assert "more reasons" not in high and "66 " in high and "not in this dataset" in high


def test_a_plot_is_as_before_after_images_that_failed_or_came_together(page, server):  # noqa: F811
    view = _view("obs/total_counts")
    view["layout"]["panelConfigs"]["cell-plot-A"]["color"] = {"type": "obs", "key": LONG, "column": ""}
    _show(page, server, "blank.zarr", view)
    page.wait_for_function(SAID, arg=["cell-plot-A", LONG], timeout=30000)
    before, during, after = page.evaluate("""async () => { const { exportWithCoverage } = await import('/static/js/utils/panel-surface.js');
        const gd = document.querySelector(".tile[data-tile-id='cell-plot-A'] .js-plotly-plot"), now = () => JSON.stringify([gd.layout.annotations, gd.layout.margin]), out = [now()];
        const wait = (ms) => new Promise((go) => setTimeout(go, ms)), seen = [];
        await exportWithCoverage(gd, async () => { seen.push(now()); throw new Error('made up'); }).catch(() => {}); out.push(seen[0], now());
        await Promise.all([exportWithCoverage(gd, () => wait(300)), wait(100).then(() => exportWithCoverage(gd, () => wait(500)))]);
        out[2] = out[2] === out[0] ? now() : out[2]; return out; }""")
    print("LAYOUT", before, "|", during, "|", after)
    assert during != before, "the case: the notice is shown for the image"
    assert after == before


GENES, CELLS = {"type": "layer", "key": "X", "column": "NOGENE"}, {"type": "layer", "key": "X", "column": "nocell"}
#: How the view names it: its focus, the plot, whether it comes as a link; and the name that is not there
NAMED = {"for its color": ({}, "cell-plot-A", {**UMAP, "color": GENES}, None, "NOGENE"),
         "as the focus": ({"focusedGene": "NOGENE"}, "cell-plot-A", {**UMAP, "color": {**GENES, "column": ""}}, None, "NOGENE"),
         "in a link": ({}, "cell-plot-A", {**UMAP, "color": GENES}, "link", "NOGENE"),
         "a cell in a link": ({}, "gene-plot-A", {"x": CELLS, "y": {**CELLS, "column": "cell_0001", "locked": True}, "z": None, "color": None}, "link", "nocell"),
         "a cell": ({}, "gene-plot-A", {"x": CELLS, "y": {**CELLS, "column": "cell_0001", "locked": True}, "z": None, "color": None}, None, "nocell"),
         "one that is there": ({}, "cell-plot-A", {**UMAP, "color": {**GENES, "column": "GENE004"}}, None, ""),
         "none": ({}, "cell-plot-A", {**UMAP, "color": {**GENES, "column": ""}}, None, "")}


@pytest.mark.parametrize("how", NAMED)
def test_the_command_draws_no_other_than_the_view_names(server, how, tmp_path):
    constants, plot, config, link, lacks = NAMED[how]
    view = {"v": 1, "constants": constants, "layout": {"v": 1, "controlState": {plot: True}, "panelConfigs": {plot: {"id": plot, "title": "A", **config}}, "hierarchy": [{"type": "tile", "id": plot, "controlsVisible": True}]}}
    done, files = _export(FIXTURE, view, tmp_path, link)
    print("NAMED", how, done.returncode, files, "SAID", done.stderr[-400:])
    for name in files:       # to be looked at
        shutil.copy(tmp_path / "out" / name, os.path.join(os.environ.get("ANNZARRO_ROW_PICTURES", str(tmp_path)), how.replace(" ", "-") + ".png"))
    if lacks:
        assert done.returncode != 0 and not files and lacks in done.stderr
    else:
        assert done.returncode == 0 and len(files) == 1


@pytest.mark.parametrize("plot, focus, name", [("cell-plot-A", "focusedGene", "GENE004"), ("gene-plot-A", "focusedCell", "cell_0007")], ids=["a gene", "a cell"])
def test_the_image_of_a_link_shows_what_the_link_names(server, plot, focus, name, tmp_path):
    """Compared by its pixels with the image of a view that has it as its focus, and with that of a view that names none."""
    def image(folder, column, constants, link):
        spec = {**GENES, "column": column}
        config = {**UMAP, "color": spec} if plot.startswith("cell") else {"x": spec, "y": {**spec, "column": "cell_0001", "locked": True}, "z": None, "color": None}
        view = {"v": 1, "constants": constants, "layout": {"v": 1, "controlState": {plot: True}, "panelConfigs": {plot: {"id": plot, "title": "A", **config}}, "hierarchy": [{"type": "tile", "id": plot, "controlsVisible": True}]}}
        (tmp_path / folder).mkdir()
        done, files = _export(FIXTURE, view, tmp_path / folder, link)
        assert done.returncode == 0 and len(files) == 1, done.stderr[-600:]
        shutil.copy(tmp_path / folder / "out" / files[0], os.path.join(os.environ.get("ANNZARRO_ROW_PICTURES", str(tmp_path)), f"{focus}-{folder}.png"))
        with Image.open(tmp_path / folder / "out" / files[0]) as drawn:
            return drawn.size, drawn.convert("RGB").tobytes()
    link, focused, none = image("link", name, {}, "link"), image("focused", name, {focus: name}, None), image("none", "", {}, None)
    print("LINK", name, "as focused", link == focused, "as none", link == none)
    assert focused != none, "the case: the two can be told apart"
    assert link == focused


@pytest.mark.parametrize("answer, says", [((500, {"error": "Too busy."}), "Too busy."), ((200, {"matches": [], "partial": True}), "not read to the end"), ((200, {"matches": [], "partial": False}), "is not in this dataset")],
                         ids=["fails", "not finished", "whole"])
def test_a_name_that_cannot_be_asked_for_holds_its_own_plot_alone(page, server, answer, says):  # noqa: F811
    configs = {"cell-plot-A": {"id": "cell-plot-A", "title": "A", **UMAP, "color": GENES}, "cell-plot-B": {"id": "cell-plot-B", "title": "B", **UMAP, "color": COUNTS}}
    view = {"v": 1, "layout": {"v": 1, "controlState": {i: True for i in configs}, "panelConfigs": configs, "hierarchy": [
        {"type": "split", "direction": "horizontal", "panes": [{"percentage": 50}] * 2, "children": [{"type": "tile", "id": i, "controlsVisible": True} for i in configs]}]}}
    page.route("**/api/v1/data/names?*", lambda route: route.fulfill(status=answer[0], json=answer[1]))
    _show(page, server, "blank.zarr", _view("obs/total_counts"))
    opened, end = page.evaluate("""async (view) => { const run = window.annzarroHeadless; const opened = await run.open({ name: 's', view }, { answerYes: true, timeoutMs: 30000 });
        return [opened, (await run.settled(['cell-plot-A', 'cell-plot-B'], { timeoutMs: 30000 })).panels]; }""", view)
    print("HELD", says, opened.get("status"), end)
    assert opened["status"] == "success", "the set is opened all the same"
    assert end["cell-plot-A"]["state"] == "error" and says in end["cell-plot-A"]["message"] and "NOGENE" in end["cell-plot-A"]["message"]
    assert end["cell-plot-B"]["state"] not in ("error", "refused")
