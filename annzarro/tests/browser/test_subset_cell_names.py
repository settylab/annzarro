"""A condition on the cell names (`_index`) is applied by the server, never dormant, and shown as one uneditable row (M2-CONTRACT 3c).

A set whose view carries `_index in [c0, c1, c2]` opens on 3 of 600 cells; the Cell subset dialog shows "Cell names: 3 listed" with Remove and no
block of conditions kept for other datasets; Apply without a change keeps the 3 cells; Remove, then Apply, restores the default.

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1.
"""
import base64
import json
import urllib.parse

import pytest

from annzarro.tests.browser.subset_menu_helpers import PLOT, make_stores, open_dialog, row, wait_count
from annzarro.tests.e2e.dsb_servers import Session, start


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("subset_names")
    data = tmp / "data"
    data.mkdir()
    make_stores(data)
    base, proc = start(tmp, data)
    yield base, str(data / "a.zarr")
    proc.terminate()
    proc.wait(20)


def _link(base, store, where=None):
    plot = {"id": PLOT, "title": PLOT, "x": {"type": "obsm", "key": "X_umap", "column": "0"}, "y": {"type": "obsm", "key": "X_umap", "column": "1"},
            "z": None, "color": {"type": "none", "key": "", "column": ""}, "pointSize": 3, "pointOpacity": 1}
    view = {"v": 1, "layout": {"v": 1, "hierarchy": [{"type": "tile", "id": PLOT, "controlsVisible": True}], "controlState": {PLOT: True},
                               "panelConfigs": {PLOT: plot}},
            "subset": {"n": None, "where": where or [{"col": "_index", "op": "in", "values": ["c0", "c1", "c2"]}]}}
    enc = base64.urlsafe_b64encode(json.dumps(view).encode()).decode().rstrip("=")
    return f"{base}/?dataset_path={urllib.parse.quote(store, safe='/')}#view={enc}"


def test_the_cell_names_condition_is_applied_shown_whole_and_removable(server):
    s = Session(server[0], width=1400, height=900)
    page = s.page
    try:
        page.goto(_link(*server))
        page.wait_for_selector(f".tile[data-tile-id='{PLOT}']", timeout=60_000)
        wait_count(page, "3 of 600")
        open_dialog(page)
        assert page.locator("#subset-conditions .subset-condition").count() == 1
        assert row(page).inner_text().startswith("Cell names: 3 listed")
        assert row(page).locator("select, input").count() == 0, "one row it cannot edit"
        assert "Not in this dataset" not in page.inner_text("#subset-conditions"), "never dormant"
        page.click("#subset-apply")
        page.wait_for_function("() => !document.querySelector('#subset-modal').classList.contains('show')")
        wait_count(page, "3 of 600")
        open_dialog(page)
        page.locator("#subset-conditions .subset-remove").first.click()
        page.wait_for_function("() => !document.getElementById('subset-apply').disabled")
        page.click("#subset-apply")
        page.wait_for_function("() => !document.querySelector('#subset-modal').classList.contains('show')")
        wait_count(page, "600")
        assert not s.errors, s.errors
    finally:
        s.close()


def test_excluding_cell_names_is_said_in_words_not_as_listed(server):
    """Review M1-fim1-2 L2: "Cell names: n listed" is for the cells that are kept; `not_in` is the opposite and says what it does."""
    s = Session(server[0], width=1400, height=900)
    page = s.page
    try:
        page.goto(_link(server[0], server[1], [{"col": "_index", "op": "not_in", "values": ["c0", "c1", "c2"]}]))
        page.wait_for_selector(f".tile[data-tile-id='{PLOT}']", timeout=60_000)
        wait_count(page, "597 of 600")
        open_dialog(page)
        said = row(page).inner_text()
        assert "listed" not in said and "_index" in said, said
        assert not s.errors, s.errors
    finally:
        s.close()
