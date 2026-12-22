"""A locked gene or cell that this dataset does not have: no other one's values are drawn in its place and its name is said,
also after the focus moves with the plot open and after the link is loaded again. One headless session on the 200-cell fixture."""
import base64
import json
import urllib.parse

from annzarro.tests.browser.test_subset_gene_panels import STORE, playwright, root  # noqa: F401  (root: the server fixture)

# per tile: how many finite X values and numeric colors the points carry, and the tile's text
READ = """() => Object.fromEntries([...document.querySelectorAll('.tile')].map(t => {
    const g = t.querySelector('.js-plotly-plot'), d = ((g && g.data) || []).filter(x => x.x && x.x.length > 2);
    const finite = (a) => Array.from(a || []).filter(v => typeof v === 'number' && Number.isFinite(v)).length;
    return [t.dataset.tileId, { x: d.reduce((n, t) => n + finite(t.x), 0), colors: d.reduce((n, t) => n + finite(t.marker && t.marker.color), 0),
                                text: t.innerText }]; }))"""
UMAP = [{"type": "obsm", "key": "X_umap", "column": c} for c in ("0", "1")]


def _locked(name):
    return {"type": "layer", "key": "X", "column": name, "locked": True}


def _link(root, panels):
    view = {"v": 1, "layout": {"v": 1, "controlState": {i: True for i in panels},
                               "panelConfigs": {i: dict(c, id=i, z=None) for i, c in panels.items()},
                               "hierarchy": [{"type": "tile", "id": i, "controlsVisible": True} for i in panels]}}
    payload = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
    return f"{root}/?dataset_path={urllib.parse.quote(STORE, safe='/')}#view={payload}"


def _check(page, panels, names, when):
    for tile, name in names.items():
        page.wait_for_function("([t, n]) => { const e = document.querySelector(`.tile[data-tile-id=\"${t}\"]`); return e && e.innerText.includes(n); }",
                               arg=[tile, name])
    got = page.evaluate(READ)
    for tile, config in panels.items():
        if config["color"].get("column") == names[tile]:
            assert got[tile]["colors"] == 0, (when, tile, "color", got[tile]["colors"])
        if config["x"].get("column") == names[tile]:
            assert got[tile]["x"] == 0, (when, tile, "x", got[tile]["x"])


def test_a_locked_gene_or_cell_that_is_missing_never_shows_another_ones_values(root):  # noqa: F811
    cases = [
        ({"cell-plot-C": {"x": UMAP[0], "y": UMAP[1], "color": _locked("NOPEGENE")},
          "gene-plot-C": {"x": _locked("cell_0001"), "y": _locked("cell_0002"), "color": _locked("NOPECELL")}},
         {"cell-plot-C": "NOPEGENE", "gene-plot-C": "NOPECELL"}),
        ({"cell-plot-X": {"x": _locked("NOPEGENE"), "y": UMAP[1], "color": {"type": "obs", "key": "cell_type", "column": ""}},
          "gene-plot-X": {"x": _locked("NOPECELL"), "y": _locked("cell_0002"), "color": _locked("cell_0001")}},
         {"cell-plot-X": "NOPEGENE", "gene-plot-X": "NOPECELL"}),
    ]
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        for panels, names in cases:
            link = _link(root, panels)
            page = browser.new_page(viewport={"width": 1400, "height": 900})
            page.goto(link)
            _check(page, panels, names, "opened")
            page.evaluate("async () => { const { DataManager } = await import('/static/js/data-manager.js');"
                          " DataManager.setFocusedGene('GENE003'); DataManager.setFocusedCell('cell_0007', false); }")
            page.wait_for_load_state("networkidle")
            _check(page, panels, names, "focus moved")
            page.goto("about:blank")
            page.goto(link)
            page.wait_for_load_state("networkidle")
            _check(page, panels, names, "loaded again")
            page.close()
        browser.close()
