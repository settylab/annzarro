"""The axis rows of the Cell and Gene Plots (.axis-selector) keep their selects inside the row in WebKit (Safari) and Chromium.

Key and column selects grow to fill the row (flex 1 1 auto) and are sized by their widest option, so a very long column name is the
case that can overflow the row or leave dead space in an engine that measures the option differently. Needs Playwright with
Chromium and WebKit; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import base64
import json
import os
import urllib.parse

import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402,F401
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser.test_select_filter import server  # noqa: E402,F401  (the 90-column store)

LONG = "a_very_long_column_name_" + "x" * 80
CELL, GENE = "cell-plot-A", "gene-plot-A"
ROWS = """(tile) => [...document.querySelectorAll('.tile[data-tile-id="' + tile + '"] .axis-selector')].filter(r => r.getClientRects().length).map(r => {
    const box = r.getBoundingClientRect();
    const kids = [...r.children].filter(e => e.getClientRects().length).map(e => e.getBoundingClientRect());
    const last = kids[kids.length - 1];
    return { n: kids.length, overflow: r.scrollWidth - r.clientWidth, outside: Math.max(0, ...kids.map(k => Math.round(k.right - box.right))),
             dead: Math.round(box.right - last.right), widths: kids.map(k => Math.round(k.width)) }; })"""


def _link(root, store):
    cfg = lambda tile, **f: {"id": tile, "title": "t", "z": None, "pointSize": 8, "pointOpacity": 1, "color": {"type": "none"}, **f}   # noqa: E731
    view = {"v": 1, "constants": {}, "layout": {"v": 1, "hierarchy": [
        {"type": "split", "direction": "horizontal", "panes": [{"percentage": 50}, {"percentage": 50}],
         "children": [{"type": "tile", "id": CELL, "controlsVisible": True}, {"type": "tile", "id": GENE, "controlsVisible": True}]}],
        "controlState": {CELL: True, GENE: True},
        "panelConfigs": {CELL: cfg(CELL, x={"type": "obsm", "key": "X_umap", "column": "0"}, y={"type": "obsm", "key": "X_umap", "column": "1"},
                                   color={"type": "obs", "key": "cell_type", "column": ""}),
                         GENE: cfg(GENE, x={"type": "var", "key": "gene_name", "column": ""}, y={"type": "var", "key": "gene_name", "column": ""})}}}
    enc = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
    return f"{root}/?dataset_path={urllib.parse.quote(store, safe='/')}#view={enc}"


@pytest.fixture(params=["chromium", "webkit"])
def page(server, request):
    with playwright.sync_playwright() as p:
        browser = getattr(p, request.param).launch()
        try:
            page = browser.new_page(viewport={"width": 1500, "height": 1000})
            page.goto(_link(server[0], server[1]))
            for tile in (CELL, GENE):
                page.wait_for_function("""(t) => { const s = document.querySelector('.tile[data-tile-id="' + t + '"] .axis-key-select');
                    return s && !s.disabled && s.options.length >= 1 && s.options[0].value !== ""; }""", arg=tile, timeout=60_000)
            yield page
        finally:
            browser.close()


@pytest.mark.parametrize("tile", [CELL, GENE])
def test_the_selects_stay_inside_the_row_with_a_long_option(page, tile):
    page.evaluate("""([t, name]) => { for (const k of document.querySelectorAll('.tile[data-tile-id="' + t + '"] .axis-key-select')) k.appendChild(new Option(name, 'long')); }""",
                  [tile, LONG])
    rows = page.evaluate(ROWS, tile)
    assert rows
    where = page.context.browser.browser_type.name
    for row in rows:
        assert row["overflow"] <= 0 and row["outside"] <= 1, f"{where} {tile}: a select leaves its row: {row}"
        assert row["dead"] <= 2, f"{where} {tile}: dead space at the end of the row: {row}"
