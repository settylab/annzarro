"""While a column a table's filter reads is still on its way, no panel that reads the table draws, counts, lists or sends its rows;
once it is there, each shows what it shows beside a table loaded whole."""
import os

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api  # noqa: F401  (required: fail, do not skip)
else:
    pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser import axis_sets, waits  # noqa: E402
from annzarro.tests.browser import test_gene_score_plots as gs  # noqa: E402
from annzarro.tests.browser.test_cell_gene_panel import GENES, P, _plot, _url, page, served  # noqa: E402,F401
from annzarro.tests.browser.test_memory_guard import SET_FREE, until  # noqa: E402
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


#: whether the badge's pop-over of a tile says these words
SAYS = """([t, words]) => ((document.querySelector(t + ' .ps-pop[data-pop="wait"]') || {}).textContent || '').includes(words)"""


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


ROOM = """async (heap) => { const { DEFAULT_MODEL } = await import('/static/js/utils/memory-guard.js');
    window.__heap ??= DEFAULT_MODEL.tableRow.heap; DEFAULT_MODEL.tableRow.heap = heap || window.__heap; }"""
FAILS = """async () => { const { DataManager } = await import('/static/js/data-manager.js'), was = DataManager.getGenes; window.__fails = true;
    DataManager.getGenes = (...a) => { if (window.__fails && /loadTableData/.test(new Error().stack)) throw new Error('made to fail'); return was(...a); }; }"""


@pytest.mark.parametrize("why,says,button", [(3 * 10**6, "At the table, press Load anyway.", "Load anyway"), (10**12, "not enough memory for every gene of the dataset", None),
                                             ("failed", "made to fail", "Load")], ids=["refused", "more than any page holds", "failed"])
def test_a_gene_table_that_is_gone_after_it_had_stood_gives_no_gene_and_its_readers_say_why(page, served, why, says, button):
    _open(page, served)
    until(page, FILLED, [CP, GP, GS, CG, P], timeout=60)
    stood = _seen(page)
    page.evaluate(FAILS) if why == "failed" else page.evaluate(ROOM, why)
    page.evaluate(SET_FREE, 10**8)
    page.click("#refresh-dataset")
    until(page, "(t) => !document.querySelector(t + ' .dataTables_scrollBody table')", _tile(TG))
    try:
        until(page, "(ids) => { const s = (" + SEEN + ")(ids); return !s.genes.length && s.analysis[0] === 'waiting' && !s.matrix[1]; }", [CP, GP, GS, CG, P])
    except AssertionError as error:
        raise AssertionError((_seen(page), page.inner_text(_tile(GS))[:400], page.inner_text(_tile(P))[-300:])) from error
    gone = _seen(page)
    assert (gone["genes"], gone["analysis"], gone["matrix"][1]) == ([], ["waiting", 0], 0), gone
    texts = {t: page.evaluate("(t) => document.querySelector(t).textContent", _tile(t)) for t in (GP, GS, P)}
    assert not [t for t in texts if says not in texts[t]], {t: x[-600:] for t, x in texts.items()}
    assert page.evaluate("(id) => window.PanelManager.getPanel(id)._debugState().gate", GS) == "resolver"
    assert "0 genes" not in page.inner_text(f"{_tile(P)} .cgene-panel")
    assert _add_from(page)[0], "Add from takes none"
    page.evaluate("() => { window.__fails = false; }")
    page.evaluate(SET_FREE, 10**9)
    if button:
        page.locator(f"#table-container-{TG} button", has_text=button).click()
        until(page, "([ids, n]) => { const s = (" + SEEN + ")(ids); return s.analysis[0] === 'open' && s.analysis[1] === n && s.matrix[1] === n && s.genes.length > 0; }", [[CP, GP, GS, CG, P], 13])
        assert _seen(page)["genes"] == stood["genes"]
    page.evaluate(ROOM, None)
    if why != "failed":
        page.click("#refresh-dataset")          # the cell table was refused beside it
    try:
        until(page, FILLED, [CP, GP, GS, CG, P], timeout=60)
    except AssertionError as error:
        raise AssertionError((_seen(page), page.inner_text(_tile(TC))[-300:], page.inner_text(_tile(TG))[-300:])) from error
    assert _seen(page) == stood


@pytest.mark.parametrize("last", ["read", "table"])
def test_cancel_ends_the_plots_own_read_and_leaves_the_table_another_plot_waits_for(page, served, last):  # noqa: F811
    """Two plots are coloured by a closed table that is being built, and one of them reads a new axis: its Cancel ends that read. The build
    goes on for both, stays in the badge, and the next Cancel stops it."""
    a, b = "cell-plot-A", "cell-plot-B"
    configs = {TC: CONFIGS[TC], **{pid: {"id": pid, "title": pid, "x": UMAP[0], "y": UMAP[1],
                                         "color": {"type": "table", "key": TC, "column": "", "label": "Shallow cells"}} for pid in (a, b)}}
    held, ended = [], []
    page.route("**/api/v1/data/obs?*", lambda r: held.append(r))
    page.goto(_url(served, [a, b], configs))
    for pid in (a, b):
        until(page, "(t) => !!((document.querySelector(t + ' .js-plotly-plot') || {}).data || []).length", _tile(pid), timeout=60)
        until(page, SAYS, [_tile(pid), "Building 'Shallow cells'"])
    page.on("requestfailed", lambda r: ended.append(r.url) if "/data/obs" in r.url else None)
    page.select_option(axis_sets.sel(_tile(a), "x", "type"), "obs")
    until(page, SAYS, [_tile(a), "Reading"])
    if last == "table":
        page.evaluate("""async (t) => { const { painter } = await import('/static/js/utils/host-binding.js');
            painter.paint(document.querySelector(t + ' .js-plotly-plot')); }""", _tile(a))
    said = gs._notice(page, _tile(a))["text"]
    assert said.startswith("Building" if last == "table" else "Reading") and "Building" in said and "Reading" in said, said

    with page.expect_event("requestfailed", lambda r: "/data/obs" in r.url, timeout=10000):      # the read ends
        gs._action(page, "cancel", _tile(a))
    page.wait_for_selector(f"{_tile(a)} .ps-tag[data-tag='cancelled']", timeout=5000)
    waits.expect_stays(lambda: len(ended) == 1, "only the one read ends: a request that Cancel leaves alone sends no event", page=page, seconds=1)
    for pid in (a, b):
        now = gs._notice(page, _tile(pid))
        assert now["state"] == "working" and now["text"].startswith("Building") and "Reading" not in now["text"], (pid, now)
        assert now["actions"] == ["cancel|Cancel"], (pid, now)

    gs._action(page, "cancel", _tile(a))
    until(page, "(t) => { const e = document.querySelector(t + ' .ps-tag[data-tag=\"wait\"]'); return !!e && e.textContent === 'Out of date'; }", _tile(b))
