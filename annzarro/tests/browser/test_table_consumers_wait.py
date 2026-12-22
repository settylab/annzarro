"""While a column a table's filter reads is still on its way, no panel that reads the table draws, counts, lists or sends its rows;
once it is there, each shows what it shows beside a table loaded whole."""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api  # noqa: F401  (required: fail, do not skip)
else:
    pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser import waits  # noqa: E402
from annzarro.tests.browser.test_cell_gene_panel import GENES, P, _plot, _url, page, served  # noqa: E402,F401
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402
from annzarro.tests.core import grouping_store as gstore  # noqa: E402

TC, TG, CP, GP, GS, CG, GA, SIG = ("cell-table-T", "gene-table-T", "cell-plot-C", "gene-plot-G", "gene-set-S", "cell-grouping-T",
                                   "cell-grouping-A", "gene-signature-S1")


def _tile(pid):
    return f'.tile[data-tile-id="{pid}"]'


def _column(key):
    return {"type": "obs", "key": key, "column": ""}


def _layer(cell):
    return {"type": "layer", "key": "logged", "column": cell}


UMAP = [{"type": "obsm", "key": "X_umap", "column": c} for c in ("0", "1")]
CONFIGS = {
    TC: {"id": TC, "title": "Shallow cells", "columns": [_column("depth")], "searchBuilderConfig": {"logic": "AND", "criteria": [
        {"data": "depth", "origData": "obs_depth_main", "condition": "<", "type": "num", "value": ["1"]}]}},
    TG: {"id": TG, "title": "Genes with a one", "columns": [{"type": "var", "key": "gene_name", "column": ""}], "searchBuilderConfig": {
        "logic": "AND", "criteria": [{"data": "gene_name", "origData": "var_gene_name_main", "condition": "contains", "type": "string", "value": ["1"]}]}},
    CP: {"id": CP, "title": "Cells", "x": UMAP[0], "y": UMAP[1], "color": {"type": "none"}, "tableFilter": TC},
    GP: {"id": GP, "title": "Genes", "x": _layer(gstore.cell(0)), "y": _layer(gstore.cell(1)), "color": {"type": "none"}, "tableFilter": TG},
    GS: {"id": GS, "title": "Analysis", "tableFilter": TG, "autoUpdate": False},
    CG: {"id": CG, "title": "Grouping of the table", "partitionings": [{"source": {"type": "table", "key": TC}}]},
    GA: {"id": GA, "title": "By type", "partitionings": [{"source": {"type": "obs", "key": "cell_type"}}]},
    P: _plot(cellAxis={"type": "cell-group", "key": GA}, sections=[{"source": TG, "rows": "genes"}]),
    SIG: {"id": SIG, "title": "Picked", "genes": [GENES[0]]},
}
OPEN = (TC, TG, CP, GP, GS, CG, P, SIG)

SEEN = """([cp, gp, gs, cg, cgene]) => {
    const traces = (id) => (document.querySelector(`.tile[data-tile-id="${id}"] .js-plotly-plot`)?.data || []);
    const panel = (id) => window.PanelManager.getPanel(id);
    const source = panel(gs)._debugState().source;
    const grouping = panel(cg)._debugState();
    const matrix = panel(cgene)._debugState();
    return { cells: traces(cp).map(t => [t.name, t.x.length]),
             genes: traces(gp).flatMap(t => Array.from(t.customdata || [])).map(v => String(Array.isArray(v) ? v[0] : v)).sort(),
             analysis: [source.status, source.count], grouping: [grouping.state, grouping.groups],
             grid: (document.querySelector(`.tile[data-tile-id="${cg}"] .cgg`) || {}).innerText || '',
             matrix: [matrix.state, matrix.features, matrix.rows && matrix.rows.length] };
}"""


def _seen(page):
    return page.evaluate(SEEN, [CP, GP, GS, CG, P])


def _add_from(page):
    """The signature's Add from row for the gene table: (disabled, its words)."""
    page.click(f"{_tile(SIG)} .gsig-addfrom")
    item = page.locator(".gsig-menu:not([hidden]) [role=menuitem]", has_text="Genes with a one")
    item.wait_for()
    said = (item.evaluate("e => e.disabled || e.getAttribute('aria-disabled') === 'true'"), item.inner_text())
    page.keyboard.press("Escape")
    return said


def _open(page, served):
    page.goto(_url(served, list(OPEN), CONFIGS))
    for pid in OPEN:
        page.wait_for_selector(_tile(pid), timeout=30000)
    page.wait_for_selector(f"{_tile(SIG)} .gsig-addfrom", timeout=30000)


#: every reader has taken its rows: both plots drawn, the analysis open, the grouping and the matrix answered
FILLED = """([cp, gp, gs, cg, cgene]) => { const s = (""" + SEEN + """)([cp, gp, gs, cg, cgene]);
    return s.cells.length === 3 && s.genes.length > 0 && s.analysis[0] === 'open' && s.grouping[0] === 'ready' && s.grid.includes('Cells')
        && s.matrix[0] === 'ready' && s.matrix[1] === 13; }"""

READY = """([ids]) => ids.every(id => window.PanelManager.getPanel(id)?.isReady?.())"""


def test_no_reader_takes_rows_before_the_filters_column_is_there(page, served):
    held, holding = [], [True]
    def hold(column):
        return lambda r: held.append(r) if holding[0] and f"columns={column}" in r.request.url else r.continue_()

    page.route("**/api/v1/data/obs?*", hold("depth"))
    page.route("**/api/v1/data/var?*", hold("gene_name"))
    _open(page, served)
    until(page, "([a, b]) => !!document.querySelector(a + ' .az-score-held') && !!document.querySelector(b + ' .az-score-held')", [_tile(TC), _tile(TG)], timeout=60)
    # everything that does not wait for the two columns has had its answer: the grouping of the plot's axis is the one request
    until(page, "([s]) => window.PanelManager.getPanel(s)._debugState().state === 'ready'", [P], timeout=60)
    until(page, "([s]) => document.querySelector(s).textContent.includes('Waiting for Genes with a one.')", [_tile(P)])
    waits.expect_stays(lambda: len(page.calls) == 1 and not _seen(page)["cells"] and not _seen(page)["genes"],
                       "a reader took rows of a table that still waits (nothing sent or drawn has no event to wait for)", page=page)
    assert held, "both columns are still on their way"
    waiting = _seen(page)
    assert (waiting["cells"], waiting["genes"]) == ([], []), "the Cell Plot and the Gene Plot draw nothing"
    assert waiting["analysis"] == ["waiting", 0], "the Gene Set Analysis takes no gene"
    assert waiting["grouping"] == ["building", None] and "Cells" not in waiting["grid"], "the Cell Grouping counts nothing"
    assert waiting["matrix"][1] == 0, "the Cell-Gene Plot lists no gene of the table"
    card = page.inner_text(f"{_tile(P)} .cgene-panel")
    assert "0 genes" not in card and "Waiting for Genes with a one." in card, card
    assert _add_from(page) == (True, "Genes with a one \u00b7 genes not known yet"), "Add from takes none"
    assert [[p["source"]["type"] for p in call["partitionings"]] for call in page.calls] == [["obs"]], "no row of a table was sent"

    holding[0] = False
    for route in held:
        route.continue_()
    until(page, READY, [[TC, TG]], timeout=60)
    until(page, FILLED, [CP, GP, GS, CG, P], timeout=60)
    late = _seen(page), _add_from(page)

    page.goto("about:blank")
    _open(page, served)
    until(page, READY, [[TC, TG]], timeout=60)
    until(page, FILLED, [CP, GP, GS, CG, P], timeout=60)
    whole = _seen(page), _add_from(page)
    assert late == whole, "each shows what it shows beside a table loaded whole"
    assert whole[0]["analysis"] == ["open", 13] and whole[0]["matrix"][1] == 13 and len(whole[0]["cells"]) == 3, whole
