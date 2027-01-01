"""A link that names a gene or a cell for a plot, and no focus, draws it. By itself: a link written by hand or by an agent, who names a column
and neither locks it nor names the focused gene.

Every value is held against the file. Real server and real browser. Needs Playwright; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import base64
import json
import urllib.parse

import anndata as ad
import numpy as np
import pytest

from annzarro.tests.browser.figure_reads import DATA_OF
from annzarro.tests.browser.loading_helpers import start_server
from annzarro.tests.browser.test_a_plot_follows_its_settings_after_other_cells_were_given_up import STORE, page  # noqa: F401  (page: a fixture)
from annzarro.tests.browser.test_panel_set_loads_closed import _choose, _save_set
from annzarro.tests.browser.test_plot_options import _change, _menu
from annzarro.tests.browser.test_view_undo import _paste_link
from annzarro.tests.browser.waits import _wait, expect_stays
from annzarro.tests.ui_helpers import wait_until_settled

A, B, G = "cell-plot-A", "cell-plot-B", "gene-plot-C"
# x by trace: the focused entity's mark is a trace of its own
DRAWN = """(id) => { const data = (""" + DATA_OF + """)(`.tile[data-tile-id='${id}'] .js-plotly-plot`) || [];
    const t = data.find((t) => t.marker && t.marker.color && typeof t.marker.color !== 'string');
    return { values: t ? Array.from(t.marker.color).map(Number) : [], x: data.map((t) => Array.from(t.x || []).map(Number)) }; }"""
HEADER = "() => [document.getElementById('focused-gene').value, document.getElementById('focused-cell').value]"
FONT = "(id) => window.PanelManager.getPanel(id).getConfig().fontSize"


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    root, proc, data = start_server(tmp_path_factory)
    yield root, data
    proc.terminate()
    proc.wait(10)


@pytest.fixture(scope="module")
def x(server):
    a = ad.read_zarr(server[1] / STORE)
    return a, np.asarray(a.X.todense() if hasattr(a.X, "todense") else a.X)


def _plot(id, color):
    return {"id": id, "x": {"type": "obsm", "key": "X_umap", "column": "0"}, "y": {"type": "obsm", "key": "X_umap", "column": "1"}, "z": None, "color": color}


def _gene(name, **more):
    return {"type": "layer", "key": "X", "column": name, **more}


def _open(page, server, panels, constants=None):  # noqa: F811
    view = {"v": 1, "layout": {"v": 1, "hierarchy": [{"type": "tile", "id": i, "controlsVisible": True} for i in panels], "panelConfigs": panels}}
    if constants:
        view["constants"] = constants
    payload = base64.urlsafe_b64encode(json.dumps(view, separators=(",", ":")).encode()).decode().rstrip("=")
    page.goto(f"{server[0]}/?dataset_path={urllib.parse.quote(str(server[1] / STORE), safe='/')}#view={payload}")
    for i in panels:
        page.wait_for_selector(f".tile[data-tile-id='{i}'] .js-plotly-plot canvas", timeout=60000, state="attached")
    wait_until_settled(page)


def _colored_by(page, x, plot, gene):  # noqa: F811
    want = np.sort(x[1][:, list(x[0].var_names).index(gene)])
    page.wait_for_function("([id, n]) => (" + DRAWN + ")(id).values.length === n", arg=[plot, len(want)], timeout=30000)
    np.testing.assert_allclose(np.sort(page.evaluate(DRAWN, plot)["values"]), want, rtol=1e-3, atol=1e-3)


def test_a_link_with_no_focus_draws_the_gene_it_names(page, server, x):  # noqa: F811
    _open(page, server, {A: _plot(A, _gene("GENE004"))})
    _colored_by(page, x, A, "GENE004")
    assert page.evaluate(HEADER)[0] == "GENE004"
    assert page.is_disabled("#view-undo"), "the focus taken from the link is no step of the user's"


def test_of_two_genes_the_first_is_the_focus_and_the_other_plot_follows_it(page, server, x):  # noqa: F811
    _open(page, server, {A: _plot(A, _gene("GENE004")), B: _plot(B, _gene("GENE005"))})
    _colored_by(page, x, A, "GENE004")
    _colored_by(page, x, B, "GENE004")


def test_a_focus_the_link_names_wins_and_a_locked_gene_stays(page, server, x):  # noqa: F811
    _open(page, server, {A: _plot(A, _gene("GENE004")), B: _plot(B, _gene("GENE005", locked=True))}, {"focusedGene": "GENE002"})
    _colored_by(page, x, A, "GENE002")
    _colored_by(page, x, B, "GENE005")


def test_a_link_with_no_focus_draws_the_cell_it_names(page, server, x):  # noqa: F811
    first, second = str(x[0].obs_names[7]), str(x[0].obs_names[9])
    axis = lambda name: {"type": "layer", "key": "X", "column": name}  # noqa: E731
    _open(page, server, {G: {"id": G, "x": axis(first), "y": axis(second), "z": None, "color": {"type": "none", "key": None, "column": None}}})
    assert page.evaluate(HEADER)[1] == first
    page.wait_for_function("([id, n]) => (" + DRAWN + ")(id).x.some((t) => t.length === n)", arg=[G, x[1].shape[1]], timeout=30000)
    np.testing.assert_allclose(np.sort(next(t for t in page.evaluate(DRAWN, G)["x"] if len(t) == x[1].shape[1])), np.sort(x[1][7]), rtol=1e-3, atol=1e-3)


def test_back_to_the_link_as_it_was_asked_gives_the_same_gene_and_no_step_more(page, server, x):  # noqa: F811
    """Back at once: the entry below may still hold the link as it was asked, and it is read the same way."""
    _open(page, server, {A: _plot(A, _gene("GENE004"))})
    _menu(page, A, "text")
    _change(page, f"#font-size-{A}", 20)
    page.keyboard.press("Escape")
    page.evaluate("() => history.back()")
    page.wait_for_function("([id]) => (" + FONT + ")(id) !== 20", arg=[A], timeout=30000)
    wait_until_settled(page)
    _colored_by(page, x, A, "GENE004")
    expect_stays(lambda: page.is_disabled("#view-undo") and page.is_enabled("#view-redo"), "nothing tells that no step of the page's own is still to come", page=page)


#: the view an address or a shared link holds, as the page reads its text
DECODE = """async (text) => { const d = await import('/static/js/utils/deeplink.js'), parts = d.parseDeepLinkLocation(new URL(text, location.href));
    return d.normalizeView(await d.decodeViewPayload(parts.payload)); }"""


def test_a_view_the_page_writes_carries_its_focus(page, server):  # noqa: F811
    """Nothing chosen by the user: the address, Share link, a panel set and the last session still name the focused gene and cell, so that no
    plot's column is read as the focus of a view of the page's own."""
    saved = []
    page.on("request", lambda r: saved.append(r.post_data) if r.method in ("POST", "PUT") and "panelConfigs" in (r.post_data or "") else None)
    page.context.grant_permissions(["clipboard-read", "clipboard-write"]) if page.context.browser.browser_type.name == "chromium" else None
    page.goto(f"{server[0]}/?dataset_path={urllib.parse.quote(str(server[1] / STORE), safe='/')}")
    plot = _choose(page, ".tile-selector", "cell-plot")
    page.select_option(f".tile[data-tile-id='{plot}'] select.axis-type-select[data-axis='color']", "layer")
    wait_until_settled(page)
    header = page.evaluate(HEADER)
    page.wait_for_function("() => location.hash.includes('view=')")
    # what the page writes is taken at the write: not every engine lets a test read the clipboard
    page.evaluate("() => { navigator.clipboard.writeText = async (t) => { window.__shared = t; }; }")
    page.click("#btn-share-link")
    _wait(page, lambda: "view=" in page.evaluate("() => window.__shared || ''"), "Share link has written its link")
    link = page.evaluate("() => window.__shared")
    _save_set(page, "carries-its-focus")
    page.evaluate("() => window.sessionManager.saveToLocalStorage()")
    kept = page.evaluate("() => Object.values(localStorage).filter((v) => v.includes('panelConfigs'))")
    documents = [page.evaluate(DECODE, page.url), page.evaluate(DECODE, link), json.loads(saved[-1]), json.loads(kept[-1])]

    def constants(document):
        if isinstance(document, str) and "constants" in document:
            document = json.loads(document)
        if not isinstance(document, (dict, list)):
            return None
        if isinstance(document, dict) and document.get("constants"):
            return document["constants"]
        return next((found for one in (document.values() if isinstance(document, dict) else document) if (found := constants(one))), None)

    for name, document in zip(("the address", "Share link", "a panel set", "the last session"), documents):
        found = constants(document) or {}
        assert [found.get("focusedGene"), found.get("focusedCell")] == header and all(header), name


def _paste(page, server, way, panels, constants=None):  # noqa: F811
    """A link with these panels, pasted into a page that shows the dataset and opened: by Open a link…, or outside any field and the notice's Open."""
    view = {"v": 1, "layout": {"v": 1, "hierarchy": [{"type": "tile", "id": i, "controlsVisible": True} for i in panels], "panelConfigs": panels}}
    if constants:
        view["constants"] = constants
    payload = base64.urlsafe_b64encode(json.dumps(view, separators=(",", ":")).encode()).decode().rstrip("=")
    address = f"{server[0]}/?dataset_path={urllib.parse.quote(str(server[1] / STORE), safe='/')}"
    page.goto(address)
    page.wait_for_selector(".panel-type-option[data-type='cell-plot']", timeout=60000)
    wait_until_settled(page)
    if way == "Open a link":
        _paste_link(page, f"{address}#view={payload}")
        page.click("#open-link-open")
    else:
        # the engine's own copy and paste: a paste event made by a script carries no text in every engine
        page.evaluate("""(text) => { const field = Object.assign(document.createElement('textarea'), { value: text, id: 'az-copied' });
            document.body.appendChild(field); field.select(); }""", f"{address}#view={payload}")
        page.keyboard.press("Control+c")
        page.evaluate("() => { const field = document.getElementById('az-copied'); field.blur(); field.remove(); }")
        page.keyboard.press("Control+v")
        page.get_by_role("button", name="Open", exact=True).click()
    for i in panels:
        page.wait_for_selector(f".tile[data-tile-id='{i}'] .js-plotly-plot canvas", timeout=60000, state="attached")
    wait_until_settled(page)


@pytest.mark.parametrize("way", ["Open a link", "pasted outside a field"])
def test_a_pasted_link_with_no_focus_draws_the_gene_it_names(page, server, x, way):  # noqa: F811
    _paste(page, server, way, {A: _plot(A, _gene("GENE004"))})
    _colored_by(page, x, A, "GENE004")
    assert page.evaluate(HEADER)[0] == "GENE004"


@pytest.mark.parametrize("way", ["Open a link", "pasted outside a field"])
def test_a_pasted_link_with_no_focus_draws_the_cell_it_names(page, server, x, way):  # noqa: F811
    first, second = str(x[0].obs_names[7]), str(x[0].obs_names[9])
    axis = lambda name: {"type": "layer", "key": "X", "column": name}  # noqa: E731
    _paste(page, server, way, {G: {"id": G, "x": axis(first), "y": axis(second), "z": None, "color": {"type": "none", "key": None, "column": None}}})
    assert page.evaluate(HEADER)[1] == first
    page.wait_for_function("([id, n]) => (" + DRAWN + ")(id).x.some((t) => t.length === n)", arg=[G, x[1].shape[1]], timeout=30000)
    np.testing.assert_allclose(np.sort(next(t for t in page.evaluate(DRAWN, G)["x"] if len(t) == x[1].shape[1])), np.sort(x[1][7]), rtol=1e-3, atol=1e-3)


@pytest.mark.parametrize("way", ["Open a link", "pasted outside a field"])
def test_a_pasted_link_keeps_the_focus_it_names(page, server, x, way):  # noqa: F811
    _paste(page, server, way, {A: _plot(A, _gene("GENE004"))}, {"focusedGene": "GENE002"})
    _colored_by(page, x, A, "GENE002")
