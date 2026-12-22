"""The layers source of a table's Columns surface (amendment-adding.md A3): a layer select and one list of the genes (in a Cell
Table) or cells (in a Gene Table), each once: the focused one first, those fixed in plots and in this table with a note, then every
name the browser holds. Never the cross product of names and layers. A column is stored as `{type, key: <layer>, column: <name>}`.

The store has six layers (X, counts, logged, scaled, spliced, unspliced), 60 cells c0 to c59 and 30 genes GENE000 to GENE029.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import base64
import json
import os
import urllib.parse

import numpy as np
import pytest

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402
else:
    playwright = pytest.importorskip("playwright.sync_api")

from annzarro.tests.browser import test_focus_outside_subset as _focus  # noqa: E402
from annzarro.tests.browser.test_memory_guard import until  # noqa: E402
from annzarro.tests.browser.test_names_dataset_scope import _serve  # noqa: E402
from annzarro.tests.server.test_focus_rows import _array, _dataframe  # noqa: E402
from annzarro.tests.zarr_compat import open_group  # noqa: E402
from annzarro.tests.browser.table_columns import SURFACE, apply_columns, open_columns  # noqa: E402

N_OBS = 60
GENES = [f"GENE{i:03d}" for i in range(30)]
LAYERS = ["counts", "logged", "scaled", "spliced", "unspliced"]


def _make_store(path):
    root = open_group(path)
    root.attrs.update({"encoding-type": "anndata", "encoding-version": "0.1.0"})
    x = (np.arange(N_OBS)[:, None] * 0.01 + np.arange(len(GENES))[None, :] * 0.001).astype(np.float32)
    _array(root, "X", x)
    layers = root.create_group("layers")
    for i, name in enumerate(LAYERS):
        _array(layers, name, x + i + 0.5)
    _array(root.create_group("obsm"), "X_umap", np.stack([np.arange(N_OBS), -np.arange(N_OBS)], 1).astype(np.float32))
    _dataframe(root, "obs", [f"c{i}" for i in range(N_OBS)], {"score": np.arange(N_OBS, dtype=np.float64)})
    _dataframe(root, "var", GENES, {"mean": np.arange(len(GENES), dtype=np.float64)})
    return str(path)


@pytest.fixture(scope="module")
def served(tmp_path_factory):
    original = _focus._make_store
    _focus._make_store = _make_store
    try:
        proc, root, store = _serve(tmp_path_factory, None)
    finally:
        _focus._make_store = original
    yield root, store
    proc.terminate()
    proc.wait(10)


@pytest.fixture
def page(served):
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1500, "height": 1000})
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            yield page
            assert not errors, errors
        finally:
            browser.close()


# the two tables: the panel, its first column, what its Layers tab reads (genes in a Cell Table, cells in a Gene Table)
KINDS = {
    "cell": dict(tid="cell-table-T", first={"type": "obs", "key": "score", "column": ""}, items=["GENE001", "GENE002", "GENE003"],
                 focus="focusedGene", word="Gene"),
    "gene": dict(tid="gene-table-T", first={"type": "var", "key": "mean", "column": ""}, items=["c1", "c2", "c3"],
                 focus="focusedCell", word="Cell"),
}
BOTH = pytest.mark.parametrize("kind", ["cell", "gene"])


def _layer(key, column):
    return {"type": "layer", "key": key, "column": column}


def _open(page, served, kind, columns, focus=None):
    """A link with the table, its first column and `columns`, the focus on `focus` (the first of the kind's items)."""
    root, store = served
    k = KINDS[kind]
    cfg = {"id": k["tid"], "title": "Table 1", "columns": [k["first"], *columns]}
    view = {"v": 1, "layout": {"v": 1, "hierarchy": [{"type": "tile", "id": k["tid"], "controlsVisible": True}],
                               "controlState": {k["tid"]: True}, "panelConfigs": {k["tid"]: cfg}}}
    if focus:
        view["constants"] = {k["focus"]: focus}
    enc = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
    page.goto(f"{root}/?dataset_path={urllib.parse.quote(store, safe='/')}#view={enc}")
    page.wait_for_selector(f"#table-container-{k['tid']} .dataTables_scrollBody", state="attached", timeout=30000)
    open_columns(page, k["tid"], "layer")
    return k


def _columns(page, k):
    return page.evaluate("(id) => window.PanelManager.getPanel(id).getConfig().columns", k["tid"])


# the rows of the list's top, as drawn: [name, note, ticked]
ROWS = """(s) => [...document.querySelectorAll(s + ' [role=option]')].slice(0, 4).map(o => [o.querySelector('.az-sf-text').textContent,
    (o.querySelector('.az-sf-alt') || {}).textContent || '', o.getAttribute('aria-selected') === 'true'])"""
LAYER = f"{SURFACE} .az-col-matrix"


def _enter(page):
    page.press(f"{SURFACE} .az-sf-field", "Enter")


def _held(page, k, column):
    until(page, "([id, c]) => (window.PanelManager.getPanel(id).getConfig().columns || []).some(x => x.type === 'layer' && x.column === c)", [k["tid"], column])


@BOTH
def test_no_cross_product(page, served, kind):
    """Two held layer columns and the focus on a third name: every name is one row, whatever the layers, and the layer is one select."""
    k = KINDS[kind]
    a, b, c = k["items"]
    _open(page, served, kind, [_layer("logged", a), _layer("counts", b)], focus=c)
    total = len(GENES) if kind == "cell" else N_OBS
    assert page.inner_text(f"{SURFACE} .az-sf-count") == str(total), "each name once"
    layers = page.eval_on_selector(LAYER, "(s) => [...s.options].map(o => o.value)")
    assert sorted(layers) == sorted(["X", *LAYERS]) and layers[0] == "X", "every layer, X first"
    assert page.evaluate("(s) => document.querySelectorAll(s + ' select').length", SURFACE) == 1


@BOTH
def test_enter_adds_the_focused_name_on_the_layer_chosen(page, served, kind):
    """The list starts on the focused name and X; Enter adds it, and the column is stored as {type, key, column}."""
    k = KINDS[kind]
    c = k["items"][2]
    _open(page, served, kind, [], focus=c)
    assert page.input_value(LAYER) == "X"
    page.select_option(LAYER, "logged")
    assert page.evaluate(ROWS, SURFACE)[0][0] == c
    page.focus(f"{SURFACE} .az-sf-field")
    _enter(page)
    _held(page, k, c)
    assert [x for x in _columns(page, k) if x["type"] == "layer"] == [{"type": "layer", "key": "logged", "column": c}]
    apply_columns(page, k["tid"])


@BOTH
def test_old_link_columns_are_listed_and_ticked(page, served, kind):
    """A link made before this change: its layer columns are cards, and the row of each is ticked on its own layer."""
    k = KINDS[kind]
    a, b, _ = k["items"]
    _open(page, served, kind, [_layer("logged", a), _layer("X", b)])
    titles = page.locator(f"{SURFACE} .az-card__title").all_inner_texts()
    assert len(titles) == 3 and a in titles[1] and b in titles[2], titles
    on_x = {r[0]: r[2] for r in page.evaluate(ROWS, SURFACE)}
    assert on_x[b] is True and on_x[a] is False, on_x
    page.select_option(LAYER, "logged")
    logged = {r[0]: r[2] for r in page.evaluate(ROWS, SURFACE)}
    assert logged[a] is True and logged[b] is False, logged
    assert sorted(x["key"] + x["column"] for x in _columns(page, k) if x["type"] == "layer") == sorted([f"logged{a}", f"X{b}"])


@BOTH
def test_item_listed_once_with_its_origin(page, served, kind):
    """A name that is focused and held on two layers is one row, noted by where it comes from."""
    k = KINDS[kind]
    a, b, _ = k["items"]
    _open(page, served, kind, [_layer("logged", a), _layer("counts", a), _layer("counts", b)], focus=a)
    rows = page.evaluate(ROWS, SURFACE)
    assert [r[:2] for r in rows[:2]] == [[a, "focused"], [b, "in this table"]], rows
    assert [r[0] for r in rows].count(a) == 1


@BOTH
def test_the_layer_and_the_source_are_remembered(page, served, kind):
    """Closing and opening the surface, and a focus change that lists the names again, keep the source and the layer."""
    k = KINDS[kind]
    a, b, _ = k["items"]
    _open(page, served, kind, [], focus=a)
    page.select_option(LAYER, "counts")
    apply_columns(page, k["tid"])
    open_columns(page, k["tid"])
    assert page.input_value(LAYER) == "counts"
    setter = "setFocusedGene" if kind == "cell" else "setFocusedCell"
    page.evaluate("async ([f, n]) => { const { DataManager } = await import('/static/js/data-manager.js'); DataManager[f](n); }", [setter, b])
    until(page, "([s, n]) => document.querySelector(s + ' [role=option] .az-sf-text').textContent === n", [SURFACE, b])
    assert page.input_value(LAYER) == "counts"


@BOTH
def test_the_focused_row_follows_the_focus_after_a_column_was_added_from_it(page, served, kind):
    """Operator, 0.9.5: add a column with the focused gene, then the focus moves: the first row names the new focus, and the old
    name, now a column of the table, is listed after it."""
    k = KINDS[kind]
    a, b, _ = k["items"]
    _open(page, served, kind, [], focus=a)
    page.focus(f"{SURFACE} .az-sf-field")
    _enter(page)
    _held(page, k, a)
    setter = "setFocusedGene" if kind == "cell" else "setFocusedCell"
    page.evaluate("async ([f, n]) => { const { DataManager } = await import('/static/js/data-manager.js'); DataManager[f](n); }", [setter, b])
    until(page, "([s, n]) => document.querySelector(s + ' [role=option] .az-sf-text').textContent === n", [SURFACE, b])
    rows = page.evaluate(ROWS, SURFACE)
    assert [r[:2] for r in rows[:2]] == [[b, "focused"], [a, "in this table"]], rows
    assert [x["column"] for x in _columns(page, k) if x["type"] == "layer"] == [a]
