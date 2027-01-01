"""Names that reach a Plotly figure are text, not Plotly's pseudo-HTML.

Plotly draws `<b>`, `<i>`, `<br>` and `<a href=...>` in trace and legend names, tick text, titles, annotations and
hover text, and fills `%{...}` in a hover template. A category, column, cell or gene name that holds them would be
drawn as formatting or as a clickable link, or be replaced by a value. These tests use a dataset whose names do, and
check that each figure shows the characters as they are.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import base64
import json
import os
import socket
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from xml.etree import ElementTree

import numpy as np
import pytest
import zarr

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402  (required: fail, do not skip)
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_image_and_its_recipe import _press  # noqa: E402
from annzarro.tests.browser.waits import _wait  # noqa: E402
from annzarro.tests.ui_helpers import wait_until_settled  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
BOLD = "<b>x</b>"
LINK = '<a href="https://example.com/p">link</a>'
TEMPLATE = "%{x}"
AMP = "a&amp;b"
KINDS = [BOLD, LINK, TEMPLATE, AMP]
CELL0 = "<b>cell</b>"
NUMCOL = "<b>num &amp; %{x}"   # a column name Plotly would draw bold, decode and fill in
N = 40
STRING = {"encoding-type": "string-array", "encoding-version": "0.2.0"}
ARRAY = {"encoding-type": "array", "encoding-version": "0.2.0"}
DATA = {}


def _port():
    """A free port the system chooses: workers that start servers together cannot pick the same one."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _strings(group, name, values):
    a = group.create_array(name, shape=(len(values),), dtype=str)
    a[:] = np.array(values, dtype=object)
    a.attrs.update(STRING)


def _store(path):
    rng = np.random.default_rng(1)
    g = zarr.open_group(str(path), mode="w")
    g.attrs.update({"encoding-type": "anndata", "encoding-version": "0.1.0"})
    obs = g.create_group("obs")
    obs.attrs.update({"_index": "_index", "column-order": ["kind", NUMCOL],
                      "encoding-type": "dataframe", "encoding-version": "0.2.0"})
    _strings(obs, "_index", [CELL0 if i == 0 else f"cell{i}" for i in range(N)])
    cat = obs.create_group("kind")
    cat.attrs.update({"ordered": False, "encoding-type": "categorical", "encoding-version": "0.2.0"})
    _strings(cat, "categories", KINDS)
    c = cat.create_array("codes", shape=(N,), dtype="int8")
    c[:] = (np.arange(N) % len(KINDS)).astype("int8")
    c.attrs.update(ARRAY)
    num = obs.create_array(NUMCOL, shape=(N,), dtype="float32")
    num[:] = rng.random(N).astype("float32")
    num.attrs.update(ARRAY)
    var = g.create_group("var")
    var.attrs.update({"_index": "_index", "column-order": [], "encoding-type": "dataframe",
                      "encoding-version": "0.2.0"})
    _strings(var, "_index", ["G1", "G2"])
    x = g.create_array("X", shape=(N, 2), dtype="float32")
    x[:] = rng.random((N, 2)).astype("float32")
    x.attrs.update(ARRAY)
    obsm = g.create_group("obsm")
    obsm.attrs.update({"encoding-type": "dict", "encoding-version": "0.1.0"})
    umap = obsm.create_array("X_umap", shape=(N, 2), dtype="float32")
    umap[:] = rng.normal(0, 1, (N, 2)).astype("float32")
    umap.attrs.update(ARRAY)
    for name in ("layers", "obsp", "uns", "varm", "varp"):
        g.create_group(name).attrs.update({"encoding-type": "dict", "encoding-version": "0.1.0"})
    zarr.consolidate_metadata(str(path))


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    data = tmp_path_factory.mktemp("data")
    _store(data / "plotly.zarr")
    home = tmp_path_factory.mktemp("home")
    DATA["store"] = str(data / "plotly.zarr")
    port = _port()
    env = dict(os.environ, ANNZARRO_HOME=str(home), ANNZARRO_HEADLESS="1",
               PYTHONPATH=REPO + os.pathsep + os.environ.get("PYTHONPATH", ""))
    proc = subprocess.Popen([sys.executable, "-m", "annzarro.cli", "start", "--host", "127.0.0.1",
                             "--port", str(port), "--data-dir", str(data), "--no-browser", "--auth-disabled"],
                            env=env, cwd=REPO, stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
    root = f"http://127.0.0.1:{port}"
    # ready when the server answers: a refused connection returns at once, so this asks again, with no pause
    deadline = time.monotonic() + 120
    ready = False
    while not ready and proc.poll() is None and time.monotonic() < deadline:
        try:
            urllib.request.urlopen(root + "/api/v1/config", timeout=1)
            ready = True
        except OSError:
            pass
    if not ready:
        proc.kill()
        pytest.fail("server did not start")
    yield root
    proc.terminate()
    proc.wait(10)


@pytest.fixture(scope="module", params=[e for e in os.environ.get("ANNZARRO_BROWSERS", "chromium").split(",") if e])
def browser(request):
    with playwright.sync_playwright() as p:
        b = getattr(p, request.param).launch()
        print("ENGINE", b.browser_type.name, b.version)
        yield b
        b.close()


UMAP = lambda c: {"type": "obsm", "key": "X_umap", "column": str(c)}   # noqa: E731


def _link_for(root, panels):
    """The URL of a view with these panels, side by side, on the test dataset."""
    ids = list(panels)
    view = {"v": 1, "layout": {"v": 1, "controlState": {i: True for i in ids}, "panelConfigs": panels,
                               "hierarchy": [{"type": "tile", "id": i, "controlsVisible": True} for i in ids]}}
    payload = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
    return f"{root}/?dataset_path={urllib.parse.quote(DATA['store'], safe='/')}#view={payload}"


def _open(browser, root, panels):
    ids = list(panels)
    page = browser.new_page(viewport={"width": 1400, "height": 1000})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)) if "due to access control checks" not in str(e) else None)      # WebKit's own line as a page is left
    page.goto(_link_for(root, panels))
    for i in ids:
        page.wait_for_selector(f".tile[data-tile-id='{i}'] .js-plotly-plot .main-svg", timeout=30000)
    page.wait_for_load_state("networkidle")
    return page, errors


def _texts(page, tile, selector):
    return page.evaluate(
        "([t, s]) => [...document.querySelectorAll(`.tile[data-tile-id='${t}'] .js-plotly-plot ${s}`)]"
        ".map(e => e.textContent)", [tile, selector])


def _plain(texts):
    """The text without the zero-width spaces that keep a `%{` from being a template."""
    return [t.replace("\u200b", "") for t in texts]


def _no_markup(page, tile):
    """No link and no bold text was made from a name: Plotly's `a` and bold tspans are absent."""
    return page.evaluate(
        "t => document.querySelectorAll(`.tile[data-tile-id='${t}'] .js-plotly-plot .main-svg a, "
        ".tile[data-tile-id='${t}'] .js-plotly-plot .main-svg tspan[style*='font-weight: bold']`).length", tile)


def _hover(page, tile, curve, point):
    """The hover box text of one point: the pointer is moved onto it, as a person's would be."""
    at = page.evaluate(
        "([t, c, p]) => { const gd = document.querySelector(`.tile[data-tile-id='${t}'] .js-plotly-plot`);"
        " const tr = gd.data[c], L = gd._fullLayout, r = gd.getBoundingClientRect();"
        " return [r.left + L.xaxis._offset + L.xaxis.l2p(tr.x[p]), r.top + L.yaxis._offset + L.yaxis.l2p(tr.y[p])]; }",
        [tile, curve, point])
    page.mouse.move(at[0] - 30, at[1] - 30)
    page.mouse.move(at[0], at[1], steps=5)
    page.wait_for_selector(".hoverlayer .hovertext", timeout=10000)
    return page.evaluate("[...document.querySelectorAll('.hoverlayer .hovertext')].map(e => e.textContent).join(' | ')")


def test_a_cell_plot_shows_names_as_they_are(server, browser):
    plot = {"id": "cell-plot-a", "title": "p", "x": UMAP(0), "y": UMAP(1), "color": {"type": "obs", "key": "kind"},
            "xaxisTitle": "<b>axis</b> %{x}", "hoverInfo": [{"type": "obs", "key": "kind"}, {"type": "obs", "key": NUMCOL}]}
    page, errors = _open(browser, server, {"cell-plot-a": plot})
    try:
        legend = _texts(page, "cell-plot-a", ".legend .legendtext")
        assert sorted(_plain(legend)) == sorted(KINDS), legend
        assert _plain(_texts(page, "cell-plot-a", ".xtitle")) == ["<b>axis</b> %{x}"]
        assert _no_markup(page, "cell-plot-a") == 0
        # the hover of a point in the category `%{x}`, and of the cell with a tag in its name
        names = page.evaluate("document.querySelector(\".tile[data-tile-id='cell-plot-a'] .js-plotly-plot\").data"
                              ".map(t => t.name)")
        names = _plain(names)
        curve = names.index(TEMPLATE)
        box = _hover(page, "cell-plot-a", curve, 0)
        plain = box.replace("\u200b", "")
        assert TEMPLATE in plain and "<b>axis</b> %{x}:" in plain, box
        assert plain.count("kind: ") == 1, f"the colour's line says it: the hover list adds no second one: {box}"
        assert f"{NUMCOL}: " in plain, f"a column's name in the hover is text: {box}"
        curve0 = next(i for i, n in enumerate(names) if n == BOLD.replace('<', '&lt;'))
        assert CELL0 in _hover(page, "cell-plot-a", curve0, 0).replace("\u200b", "")
        assert _no_markup(page, "cell-plot-a") == 0
        assert not errors, errors
    finally:
        page.close()


def test_a_saved_image_shows_the_names_as_they_are(server, browser):
    """Export, SVG: the groups in the file's legend are those of the plot. The user opened the plot by a link and pressed the button."""
    plot = {"id": "cell-plot-a", "title": "p", "x": UMAP(0), "y": UMAP(1), "color": {"type": "obs", "key": "kind"}}
    page, errors = _open(browser, server, {"cell-plot-a": plot})
    try:
        assert sorted(_plain(_texts(page, "cell-plot-a", ".legend .legendtext"))) == sorted(KINDS), "the case: the plot shows them"
        with page.expect_download(timeout=60000) as got:
            _press(page, "cell-plot-a", "svg", "full")
        with open(got.value.path(), encoding="utf-8") as file:
            root = ElementTree.fromstring(file.read())
        legend = ["".join(e.itertext()) for e in root.iter("{http://www.w3.org/2000/svg}text") if "legendtext" in e.get("class", "")]
        assert sorted(_plain(legend)) == sorted(KINDS), f"AT THE QUESTION: {legend}"
        assert not errors, errors
    finally:
        page.close()


COPIED = """() => { window.__copied = null; const own = DataTransfer.prototype.setData;
    DataTransfer.prototype.setData = function (type, text) { if (type === 'text/plain') window.__copied = text; return own.call(this, type, text); };
    if (navigator.clipboard) navigator.clipboard.writeText = async (text) => { window.__copied = text; }; }"""


@pytest.mark.parametrize("name", [AMP, BOLD, TEMPLATE])
def test_c_copies_the_names_as_they_are(server, browser, name):
    """The user holds the mouse over a point and presses C: the text the page hands to the clipboard has the group, the axis and the cell by their names."""
    plot = {"id": "cell-plot-a", "title": "p", "x": UMAP(0), "y": UMAP(1), "color": {"type": "obs", "key": "kind"}, "xaxisTitle": "B & T", "pointSize": 12}
    page, errors = _open(browser, server, {"cell-plot-a": plot})
    try:
        names = _plain(page.evaluate("document.querySelector(\".tile[data-tile-id='cell-plot-a'] .js-plotly-plot\").data.map(t => t.name)"))
        _hover(page, "cell-plot-a", names.index(name.replace("&", "&amp;").replace("<", "&lt;")), 0)      # on its way the mouse passes other cells
        _wait(page, lambda: name in _plain([page.evaluate("[...document.querySelectorAll('.hoverlayer .hovertext')].map(e => e.textContent).join(' | ')")])[0], "the case: the label is that of the group", timeout=10)
        page.evaluate(COPIED)
        page.keyboard.press("c")
        page.wait_for_function("() => window.__copied !== null", timeout=10000)
        lines = page.evaluate("() => window.__copied").split("\n")
        assert any(line.endswith(name) for line in lines) and any(line.startswith("B & T: ") for line in lines), f"AT THE QUESTION: {lines}"
        assert name != BOLD or lines[0] == CELL0, f"AT THE QUESTION: the cell's name: {lines}"
        assert not any("\u200b" in line for line in lines), lines
        assert not errors, errors
    finally:
        page.close()


HIDDEN = """() => document.querySelector(".tile[data-tile-id='cell-plot-a'] .js-plotly-plot")._fullData.filter((t) => t.visible === 'legendonly').map((t) => t.name)"""


@pytest.mark.parametrize("name", [AMP, BOLD])
def test_a_group_hidden_by_its_legend_entry_is_found_by_its_name(server, browser, name):
    """The user clicks the entry, changes the size of the points, refreshes, and clicks the entry again. A name that reads as an entity goes as any other."""
    plot = {"id": "cell-plot-a", "title": "p", "x": UMAP(0), "y": UMAP(1), "color": {"type": "obs", "key": "kind"}}
    page, errors = _open(browser, server, {"cell-plot-a": plot})
    drawn = [name.replace("&", "&amp;").replace("<", "&lt;")]      # as Plotly has it

    def hidden():
        return sorted(set(_plain(page.evaluate(HIDDEN))))      # the points of a group and its entry are traces of one name

    def click():
        entries = page.locator(".tile[data-tile-id='cell-plot-a'] .legend .traces")
        at = _plain(_texts(page, "cell-plot-a", ".legend .traces .legendtext")).index(name)
        entries.nth(at).locator(".legendtoggle").click()
    try:
        click()
        _wait(page, lambda: hidden() == drawn, "the entry hides its group", timeout=10)
        page.fill("#point-size-input-cell-plot-a", "14")
        page.press("#point-size-input-cell-plot-a", "Tab")
        wait_until_settled(page)
        assert hidden() == drawn, "another size of the points"
        page.click("#refresh-dataset")
        page.wait_for_load_state("networkidle")
        wait_until_settled(page)
        assert hidden() == drawn, "a Refresh"
        click()
        _wait(page, lambda: hidden() == [], "the entry shows it again", timeout=10)
        click()
        _wait(page, lambda: hidden() == drawn, "and hides it", timeout=10)
        page.reload()
        page.wait_for_selector(".tile[data-tile-id='cell-plot-a'] .js-plotly-plot .legend .legendtext", timeout=30000)
        wait_until_settled(page)
        print("PRINT after a reload", name, "hidden:", hidden())
        assert not errors, errors
    finally:
        page.close()


def test_a_colour_bar_title_shows_the_column_name_as_it_is(server, browser):
    plot = {"id": "cell-plot-a", "title": "p", "x": UMAP(0), "y": UMAP(1), "color": {"type": "obs", "key": NUMCOL}}
    page, errors = _open(browser, server, {"cell-plot-a": plot})
    try:
        titles = _texts(page, "cell-plot-a", ".colorbar .cbtitle")
        assert titles and NUMCOL in _plain(titles)[0], titles
        assert _no_markup(page, "cell-plot-a") == 0
        assert not errors, errors
    finally:
        page.close()


def test_a_gene_plot_shows_cell_names_as_they_are(server, browser):
    plot = {"id": "gene-plot-a", "title": "p", "x": UMAP(0), "y": UMAP(1), "color": {"type": "obs", "key": "kind"}}
    page, errors = _open(browser, server, {"gene-plot-a": plot})
    try:
        legend = _texts(page, "gene-plot-a", ".legend .legendtext")
        assert sorted(_plain(legend)) == sorted(KINDS), legend
        assert _no_markup(page, "gene-plot-a") == 0
    finally:
        page.close()


COUNT_FIGURES = """async (names) => {
  const M = await import('/static/js/utils/count-plot-model.js');
  const D = await import('/static/js/panels/cell-count/draw.js');
  const T = await import('/static/js/utils/plot-theme.js');
  const norm = (c) => M.normalizeCountPlot({version: 1, ...c}).config;
  const obs = (key, extra = {}) => ({source: {type: 'obs', key}, ...extra});
  const contract = ({counts, ...r}) => ({reply: {n_shown: r.n_counted, ...r, axes: r.axes.map((a) => ({n_outside: [0, 0], ...a}))}, counts, measures: null});
  const make = (config, reply, inputs) => ({config, table: M.countTable(config, M.readGrid(contract(reply)), inputs.map((input) => ({input})))});
  const words = {count: 'Cell count', fill: 'Fill', hoverCount: 'Cells', hoverShare: 'Share', share: () => 'Share', measure: () => 'Measure', topLevel: () => 'Top level'};
  const opts = {options: {labels: 'count', fade: true}, words, inputNames: {x: names.input, y: 'row', split: names.input, factor: 'f'},
    palette: ['#1b9e77', '#d95f02', '#7570b3'], theme: T.PLOT_PALETTES.light};
  const levels = names.levels.map((n) => 'c:' + n);
  const cases = {
    bar: make(norm({mode: 'bar', x: obs('k'), split: obs('s')}), {axes: [{levels}, {levels: ['c:p', 'c:q']}], counts: levels.flatMap(() => [3, 4]), n_counted: 28}, ['x', 'split']),
    pie: make(norm({mode: 'pie', x: obs('k')}), {axes: [{levels}], counts: levels.map(() => 10), n_counted: 40}, ['x']),
  };
  const out = {};
  for (const [name, {config, table}] of Object.entries(cases)) {
    const fig = D.countFigure(config, table, opts);
    const div = document.createElement('div');
    div.style.width = '700px'; div.style.height = '450px';
    document.body.appendChild(div);
    await Plotly.newPlot(div, fig.data, fig.layout);
    const q = (s) => [...div.querySelectorAll(s)].map((e) => e.textContent);
    out[name] = {legend: q('.legend .legendtext'), ticks: q('.xtick text, .ytick text'), xtitle: q('.xtitle'),
                 markup: div.querySelectorAll('.main-svg a, .main-svg tspan[style*="font-weight: bold"]').length,
                 names: div._fullData.map((t) => t.name), hovertext: div._fullData.flatMap((t) => t.hovertext || [])};
    Plotly.purge(div); div.remove();
  }
  return out;
}"""


def test_a_count_plot_shows_level_and_input_names_as_they_are(server, browser):
    page = browser.new_page()
    try:
        page.goto(server + "/")
        page.wait_for_function("() => typeof Plotly !== 'undefined'")
        out = page.evaluate(COUNT_FIGURES, {"input": "<b>input</b> %{x}", "levels": KINDS})
        for kind in ("bar", "pie"):
            got = out[kind]
            assert got["markup"] == 0, (kind, got)
            shown = _plain(got["legend"] + got["ticks"] + got["xtitle"])
            assert any(BOLD in t for t in shown) or kind == "pie", (kind, shown)
            assert not any(t == "x" or t == "link" for t in shown), (kind, shown)
        assert _plain(out["bar"]["xtitle"]) == ["<b>input</b> %{x}"], out["bar"]["xtitle"]
        assert any("a&amp;b" in t for t in _plain(out["bar"]["ticks"])), out["bar"]["ticks"]
    finally:
        page.close()
